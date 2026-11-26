"""Polite HTTP fetching for ingestion: timeouts, UA, robots.txt, throttling."""

from __future__ import annotations

import time
import urllib.robotparser
from collections.abc import Callable, Mapping
from urllib.parse import urlparse

import httpx

USER_AGENT = "job-tracker-api/0.1 (+https://github.com/cassi/job-tracker-api)"
DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_MIN_INTERVAL_SECONDS = 1.5
# Bounded 429 retries: backoff base doubles per attempt, capped, and any
# Retry-After hint wins. Keeps a rate-limited run from dying on page 1.
MAX_RATE_LIMIT_RETRIES = 3
RATE_LIMIT_BACKOFF_SECONDS = 5.0
MAX_RATE_LIMIT_SLEEP_SECONDS = 60.0


class FetchError(RuntimeError):
    """Raised when a source cannot be fetched (network/HTTP/robots failures)."""


class PoliteHttpClient:
    """httpx wrapper enforcing timeout, UA, robots.txt, and per-host pacing."""

    def __init__(
        self,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        min_interval_seconds: float = DEFAULT_MIN_INTERVAL_SECONDS,
        sleep: Callable[[float], None] = time.sleep,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._client = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/json"},
            transport=transport,
        )
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._min_interval = min_interval_seconds
        self._last_hit: dict[str, float] = {}
        self._sleep = sleep

    def close(self) -> None:
        self._client.close()

    def _send(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str],
        json_body: object | None = None,
        form: Mapping[str, str] | None = None,
        files: Mapping[str, tuple[str, str, bytes]] | None = None,
    ) -> httpx.Response:
        """Send one request, retrying 429s with backoff / Retry-After."""
        for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
            try:
                if json_body is not None:
                    response = self._client.request(
                        method, url, headers=dict(headers), json=json_body
                    )
                elif files is not None or form is not None:
                    response = self._client.request(
                        method,
                        url,
                        headers=dict(headers),
                        data=dict(form) if form is not None else None,
                        files=(
                            {
                                name: (filename, data, content_type)
                                for name, (filename, content_type, data) in files.items()
                            }
                            if files is not None
                            else None
                        ),
                    )
                else:
                    response = self._client.request(method, url, headers=dict(headers))
            except httpx.HTTPError as exc:
                raise FetchError(f"{method} {url} failed: {exc}") from exc
            if response.status_code != 429 or attempt == MAX_RATE_LIMIT_RETRIES:
                try:
                    response.raise_for_status()
                except httpx.HTTPError as exc:
                    raise FetchError(f"{method} {url} failed: {exc}") from exc
                return response
            self._sleep(_rate_limit_delay(response, attempt))
        raise AssertionError("unreachable")

    def get_text(self, url: str, *, headers: Mapping[str, str] | None = None) -> str:
        """GET ``url`` and return the body as text, honoring robots.txt."""
        self._check_robots(url)
        self._throttle(url)
        response = self._send(
            "GET",
            url,
            headers={"Accept": "text/html,application/json", **(headers or {})},
        )
        return response.text

    def get_json(self, url: str) -> object:
        """GET ``url`` and return the decoded JSON body."""
        self._check_robots(url)
        self._throttle(url)
        response = self._send("GET", url, headers={"Accept": "application/json"})
        try:
            return response.json()
        except ValueError as exc:
            raise FetchError(f"GET {url} failed: {exc}") from exc

    def post(
        self,
        url: str,
        payload: object,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        """POST a JSON body and return the raw response.

        Used by JSON-RPC/SSE endpoints (e.g. the Sólides MCP server) where
        the caller needs response headers such as ``mcp-session-id`` and
        the unparsed body.
        """
        self._check_robots(url)
        self._throttle(url)
        return self._send(
            "POST",
            url,
            headers={"Accept": "application/json, text/event-stream", **(headers or {})},
            json_body=payload,
        )

    def post_multipart(
        self,
        url: str,
        *,
        form: Mapping[str, str],
        files: Mapping[str, tuple[str, str, bytes]],
    ) -> httpx.Response:
        """POST ``multipart/form-data`` (ATS application submissions).

        ``files`` maps field name -> ``(filename, content_type, bytes)``.
        """
        self._check_robots(url)
        self._throttle(url)
        return self._send(
            "POST",
            url,
            headers={"Accept": "application/json"},
            form=form,
            files=files,
        )

    def _throttle(self, url: str) -> None:
        if self._min_interval <= 0:
            return
        parsed = urlparse(url)
        host = f"{parsed.scheme}://{parsed.netloc}"
        now = time.monotonic()
        elapsed = now - self._last_hit.get(host, 0.0)
        if elapsed < self._min_interval:
            self._sleep(self._min_interval - elapsed)
        self._last_hit[host] = time.monotonic()

    def _check_robots(self, url: str) -> None:
        parsed = urlparse(url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        if base not in self._robots:
            self._robots[base] = self._load_robots(base)
        parser = self._robots[base]
        if parser is not None and not parser.can_fetch(USER_AGENT, url):
            raise FetchError(f"robots.txt disallows {url}")

    def _load_robots(self, base: str) -> urllib.robotparser.RobotFileParser | None:
        parser = urllib.robotparser.RobotFileParser()
        try:
            response = self._client.get(f"{base}/robots.txt")
        except httpx.HTTPError:
            return None
        if response.status_code != 200:
            return None
        parser.parse(response.text.splitlines())
        return parser


def _rate_limit_delay(response: httpx.Response, attempt: int) -> float:
    """Sleep hint for a 429: Retry-After seconds wins, else capped backoff."""
    retry_after = response.headers.get("Retry-After")
    if retry_after is not None:
        try:
            hinted = float(retry_after)
        except ValueError:
            hinted = -1.0
        if hinted >= 0:
            return min(hinted, MAX_RATE_LIMIT_SLEEP_SECONDS)
    backoff: float = RATE_LIMIT_BACKOFF_SECONDS * (2**attempt)
    return min(backoff, MAX_RATE_LIMIT_SLEEP_SECONDS)

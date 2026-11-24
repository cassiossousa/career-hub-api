"""Polite HTTP fetching for ingestion: timeouts, UA, robots.txt, throttling."""

from __future__ import annotations

import time
import urllib.robotparser
from collections.abc import Mapping
from urllib.parse import urlparse

import httpx

USER_AGENT = "job-tracker-api/0.1 (+https://github.com/cassi/job-tracker-api)"
DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_MIN_INTERVAL_SECONDS = 1.5


class FetchError(RuntimeError):
    """Raised when a source cannot be fetched (network/HTTP/robots failures)."""


class PoliteHttpClient:
    """httpx wrapper enforcing timeout, UA, robots.txt, and per-host pacing."""

    def __init__(
        self,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        min_interval_seconds: float = DEFAULT_MIN_INTERVAL_SECONDS,
    ) -> None:
        self._client = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/json"},
        )
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._min_interval = min_interval_seconds
        self._last_hit: dict[str, float] = {}

    def close(self) -> None:
        self._client.close()

    def get_text(self, url: str, *, headers: Mapping[str, str] | None = None) -> str:
        """GET ``url`` and return the body as text, honoring robots.txt."""
        self._check_robots(url)
        self._throttle(url)
        try:
            response = self._client.get(url, headers=headers or {})
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise FetchError(f"GET {url} failed: {exc}") from exc
        return response.text

    def get_json(self, url: str) -> object:
        """GET ``url`` and return the decoded JSON body."""
        self._check_robots(url)
        self._throttle(url)
        try:
            response = self._client.get(url, headers={"Accept": "application/json"})
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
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
        try:
            response = self._client.post(
                url,
                json=payload,
                headers={"Accept": "application/json, text/event-stream", **(headers or {})},
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise FetchError(f"POST {url} failed: {exc}") from exc
        return response

    def _throttle(self, url: str) -> None:
        if self._min_interval <= 0:
            return
        parsed = urlparse(url)
        host = f"{parsed.scheme}://{parsed.netloc}"
        now = time.monotonic()
        elapsed = now - self._last_hit.get(host, 0.0)
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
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

"""Polite HTTP fetching for ingestion: timeouts, UA, robots.txt."""

from __future__ import annotations

import urllib.robotparser
from urllib.parse import urlparse

import httpx

USER_AGENT = "job-tracker-api/0.1 (+https://github.com/cassi/job-tracker-api)"
DEFAULT_TIMEOUT_SECONDS = 15.0


class FetchError(RuntimeError):
    """Raised when a source cannot be fetched (network/HTTP/parse)."""


class PoliteHttpClient:
    """httpx wrapper enforcing timeout, UA, and robots.txt per host."""

    def __init__(self, *, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        self._client = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/json"},
        )
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    def close(self) -> None:
        self._client.close()

    def get_text(self, url: str) -> str:
        """GET ``url`` and return the body as text, honoring robots.txt."""
        self._check_robots(url)
        try:
            response = self._client.get(url)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise FetchError(f"GET {url} failed: {exc}") from exc
        return response.text

    def get_json(self, url: str) -> object:
        """GET ``url`` and return the decoded JSON body."""
        self._check_robots(url)
        try:
            response = self._client.get(url, headers={"Accept": "application/json"})
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise FetchError(f"GET {url} failed: {exc}") from exc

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

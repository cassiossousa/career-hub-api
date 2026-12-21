"""Shared stubbed-HTTP fake for ingestion fetcher tests (no network)."""

from __future__ import annotations

import contextlib
import json
from collections.abc import Callable, Iterator, Mapping

import httpx

from job_tracker_api.infrastructure.ingestion_http import (
    FetchError,
    PoliteHttpClient,
)

PostHandler = Callable[[str, object, Mapping[str, str] | None], httpx.Response]


@contextlib.contextmanager
def client_ctx(
    responses: list[httpx.Response],
) -> Iterator[tuple[PoliteHttpClient, list[httpx.Request]]]:
    """Yield a PoliteHttpClient over canned responses plus its request log."""
    calls: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return responses.pop(0)

    client = PoliteHttpClient(
        min_interval_seconds=0,
        sleep=lambda _s: None,
        transport=httpx.MockTransport(handle),
    )
    try:
        yield client, calls
    finally:
        client.close()


class FakeHttp(PoliteHttpClient):
    """PoliteHttpClient stand-in serving canned responses; no sockets."""

    def __init__(self) -> None:
        self.get_calls: list[str] = []
        self.get_headers: list[Mapping[str, str] | None] = []
        self.posts: list[tuple[str, object]] = []
        self._get_responses: dict[str, str] = {}
        self._post_handler: PostHandler = lambda url, payload, headers: httpx.Response(500)

    def queue_get(self, url: str, text: str) -> None:
        self._get_responses[url] = text

    def set_post_handler(self, handler: PostHandler) -> None:
        self._post_handler = handler

    def get_text(self, url: str, *, headers: Mapping[str, str] | None = None) -> str:
        self.get_calls.append(url)
        self.get_headers.append(headers)
        if url not in self._get_responses:
            raise FetchError(f"unexpected GET {url}")
        return self._get_responses[url]

    def get_json(self, url: str) -> object:
        return json.loads(self.get_text(url))

    def post(
        self,
        url: str,
        payload: object,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        self.posts.append((url, payload))
        return self._post_handler(url, payload, headers)

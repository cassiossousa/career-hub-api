"""PoliteHttpClient rate-limit retry tests via MockTransport (no sockets)."""

from __future__ import annotations

import httpx
import pytest

from job_tracker_api.infrastructure.ingestion_http import (
    MAX_RATE_LIMIT_RETRIES,
    FetchError,
    PoliteHttpClient,
)

URL = "https://example.com/feed"


def _client(handler: httpx.MockTransport, sleeps: list[float]) -> PoliteHttpClient:
    return PoliteHttpClient(
        min_interval_seconds=0,
        sleep=sleeps.append,
        transport=handler,
    )


def _handler(responses: list[httpx.Response], calls: list[str]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return responses.pop(0)

    return httpx.MockTransport(handle)


def test_get_retries_429_then_succeeds() -> None:
    calls: list[str] = []
    sleeps: list[float] = []
    transport = _handler(
        [httpx.Response(429), httpx.Response(200, text="ok")],
        calls,
    )
    client = _client(transport, sleeps)
    assert client.get_text(URL) == "ok"
    assert sleeps == [5.0]


def test_post_honors_retry_after_header() -> None:
    calls: list[str] = []
    sleeps: list[float] = []
    transport = _handler(
        [
            httpx.Response(429, headers={"Retry-After": "30"}),
            httpx.Response(200, json={"ok": True}),
        ],
        calls,
    )
    client = _client(transport, sleeps)
    response = client.post(URL, {"page": 1})
    assert response.status_code == 200
    assert sleeps == [30.0]


def test_persistent_429_fails_after_bounded_retries() -> None:
    calls: list[str] = []
    sleeps: list[float] = []
    transport = _handler(
        [httpx.Response(429) for _ in range(MAX_RATE_LIMIT_RETRIES + 1)],
        calls,
    )
    client = _client(transport, sleeps)
    with pytest.raises(FetchError, match="429"):
        client.get_text(URL)
    page_calls = [c for c in calls if c.endswith("/feed")]
    assert len(sleeps) == MAX_RATE_LIMIT_RETRIES
    assert len(page_calls) == MAX_RATE_LIMIT_RETRIES + 1


def test_user_agent_identifies_repo() -> None:
    seen: dict[str, str] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        seen["ua"] = request.headers.get("user-agent", "")
        return httpx.Response(200, text="ok")

    client = _client(httpx.MockTransport(handle), [])
    assert client.get_text(URL) == "ok"
    assert seen["ua"].startswith("career-hub-api/")


def test_non_429_error_does_not_retry() -> None:
    calls: list[str] = []
    sleeps: list[float] = []
    transport = _handler([httpx.Response(500)], calls)
    client = _client(transport, sleeps)
    with pytest.raises(FetchError):
        client.get_text(URL)
    assert sleeps == []

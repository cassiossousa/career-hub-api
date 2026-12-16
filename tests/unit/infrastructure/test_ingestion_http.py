"""PoliteHttpClient rate-limit retry tests via MockTransport (no sockets)."""

from __future__ import annotations

import time

import httpx
import pytest

from job_tracker_api.infrastructure.ingestion_http import (
    MAX_RATE_LIMIT_RETRIES,
    USER_AGENT,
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
    with pytest.raises(FetchError) as excinfo:
        client.get_text(URL)
    assert str(excinfo.value).startswith("GET https://example.com/feed failed")
    assert sleeps == []


def test_transport_error_names_method_and_url() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        raise httpx.ConnectError("refused")

    client = _client(httpx.MockTransport(handle), [])
    with pytest.raises(FetchError) as excinfo:
        client.get_text(URL)
    assert str(excinfo.value).startswith("GET https://example.com/feed failed")


def _ok_transport() -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text="ok")

    return httpx.MockTransport(handle)


def test_get_text_sends_exact_headers_and_method() -> None:
    seen: dict[str, str] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        seen["method"] = request.method
        seen["accept"] = request.headers.get("accept", "")
        seen["ua"] = request.headers.get("user-agent", "")
        seen["custom"] = request.headers.get("x-custom", "")
        return httpx.Response(200, text="ok")

    client = _client(httpx.MockTransport(handle), [])
    assert client.get_text(URL, headers={"X-Custom": "v"}) == "ok"
    assert seen == {
        "method": "GET",
        "accept": "text/html,application/json",
        "ua": USER_AGENT,
        "custom": "v",
    }


def test_get_json_sends_json_accept_header() -> None:
    seen: dict[str, str] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        seen["method"] = request.method
        seen["accept"] = request.headers.get("accept", "")
        return httpx.Response(200, json={"a": 1})

    client = _client(httpx.MockTransport(handle), [])
    assert client.get_json(URL) == {"a": 1}
    assert seen == {"method": "GET", "accept": "application/json"}


def test_get_json_invalid_body_raises_with_url() -> None:
    transport = _handler([httpx.Response(200, text="not json")], [])
    client = _client(transport, [])
    with pytest.raises(FetchError) as excinfo:
        client.get_json(URL)
    assert str(excinfo.value).startswith("GET https://example.com/feed failed")


def test_post_sends_json_body_and_event_stream_accept() -> None:
    seen: dict[str, object] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        seen["method"] = request.method
        seen["accept"] = request.headers.get("accept", "")
        seen["body"] = request.read()
        return httpx.Response(200, json={"ok": True})

    client = _client(httpx.MockTransport(handle), [])
    response = client.post(URL, {"page": 1})
    assert response.status_code == 200
    assert seen["method"] == "POST"
    assert seen["accept"] == "application/json, text/event-stream"
    assert seen["body"] == b'{"page":1}'


def test_client_follows_redirects() -> None:
    calls: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/feed":
            return httpx.Response(302, headers={"Location": "/feed-final"})
        return httpx.Response(200, text="landed")

    client = _client(httpx.MockTransport(handle), [])
    assert client.get_text(URL) == "landed"
    assert len(calls) == 3


def test_header_names_use_canonical_case() -> None:
    raw: list[tuple[bytes, bytes]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        raw.extend(request.headers.raw)
        return httpx.Response(200, json={"a": 1})

    client = _client(httpx.MockTransport(handle), [])
    client.get_text(URL)
    client.get_json(URL)
    client.post(URL, {"p": 1})
    assert (b"User-Agent", USER_AGENT.encode()) in raw
    assert (b"Accept", b"text/html,application/json") in raw
    assert (b"Accept", b"application/json") in raw
    assert (b"Accept", b"application/json, text/event-stream") in raw


def _throttle_client(
    monkeypatch: pytest.MonkeyPatch, ticks: list[float]
) -> tuple[PoliteHttpClient, list[float]]:
    it = iter(ticks)
    monkeypatch.setattr(time, "monotonic", lambda: next(it))
    sleeps: list[float] = []
    client = PoliteHttpClient(
        min_interval_seconds=1.5,
        sleep=sleeps.append,
        transport=_ok_transport(),
    )
    return client, sleeps


def test_throttle_sleeps_only_the_remaining_interval(monkeypatch: pytest.MonkeyPatch) -> None:
    client, sleeps = _throttle_client(monkeypatch, [100.0, 100.0, 101.0, 101.0])
    client.get_text("https://a.com/x")
    assert sleeps == []
    client.get_text("https://a.com/y")
    assert sleeps == [0.5]


def test_throttle_does_not_sleep_at_exact_interval(monkeypatch: pytest.MonkeyPatch) -> None:
    client, sleeps = _throttle_client(monkeypatch, [100.0, 100.0, 101.5, 101.5])
    client.get_text("https://a.com/x")
    client.get_text("https://a.com/y")
    assert sleeps == []


def test_throttle_tracks_hosts_independently(monkeypatch: pytest.MonkeyPatch) -> None:
    client, sleeps = _throttle_client(monkeypatch, [100.0, 100.0, 100.5, 100.5])
    client.get_text("https://a.com/x")
    client.get_text("https://b.com/x")
    assert sleeps == []


def test_throttle_first_hit_baselines_at_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    it = iter([0.5, 0.5])
    monkeypatch.setattr(time, "monotonic", lambda: next(it))
    sleeps: list[float] = []
    client = PoliteHttpClient(
        min_interval_seconds=1.0,
        sleep=sleeps.append,
        transport=_ok_transport(),
    )
    client.get_text("https://a.com/x")
    assert sleeps == pytest.approx([0.5])


def test_throttle_sub_second_interval_still_paces(monkeypatch: pytest.MonkeyPatch) -> None:
    it = iter([100.0, 100.0, 100.4, 100.4])
    monkeypatch.setattr(time, "monotonic", lambda: next(it))
    sleeps: list[float] = []
    client = PoliteHttpClient(
        min_interval_seconds=0.5,
        sleep=sleeps.append,
        transport=_ok_transport(),
    )
    client.get_text("https://a.com/x")
    client.get_text("https://a.com/y")
    assert sleeps == pytest.approx([0.1])


def test_robots_disallow_blocks_fetch() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /")
        return httpx.Response(200, text="ok")

    client = _client(httpx.MockTransport(handle), [])
    with pytest.raises(FetchError) as excinfo:
        client.get_text(URL)
    assert "robots.txt disallows" in str(excinfo.value)
    assert URL in str(excinfo.value)


def test_retry_after_zero_sleeps_zero() -> None:
    calls: list[str] = []
    sleeps: list[float] = []
    transport = _handler(
        [
            httpx.Response(429, headers={"Retry-After": "0"}),
            httpx.Response(200, text="ok"),
        ],
        calls,
    )
    client = _client(transport, sleeps)
    assert client.get_text(URL) == "ok"
    assert sleeps == [0.0]


def test_retry_after_fractional_sleeps_hint() -> None:
    calls: list[str] = []
    sleeps: list[float] = []
    transport = _handler(
        [
            httpx.Response(429, headers={"Retry-After": "0.5"}),
            httpx.Response(200, text="ok"),
        ],
        calls,
    )
    client = _client(transport, sleeps)
    assert client.get_text(URL) == "ok"
    assert sleeps == [0.5]


def test_invalid_retry_after_falls_back_to_backoff() -> None:
    calls: list[str] = []
    sleeps: list[float] = []
    transport = _handler(
        [
            httpx.Response(429, headers={"Retry-After": "soon"}),
            httpx.Response(200, text="ok"),
        ],
        calls,
    )
    client = _client(transport, sleeps)
    assert client.get_text(URL) == "ok"
    assert sleeps == [5.0]


def test_backoff_doubles_on_each_retry() -> None:
    calls: list[str] = []
    sleeps: list[float] = []
    transport = _handler(
        [httpx.Response(429), httpx.Response(429), httpx.Response(200, text="ok")],
        calls,
    )
    client = _client(transport, sleeps)
    assert client.get_text(URL) == "ok"
    assert sleeps == [5.0, 10.0]


def test_retry_after_is_capped() -> None:
    calls: list[str] = []
    sleeps: list[float] = []
    transport = _handler(
        [
            httpx.Response(429, headers={"Retry-After": "120"}),
            httpx.Response(200, text="ok"),
        ],
        calls,
    )
    client = _client(transport, sleeps)
    assert client.get_text(URL) == "ok"
    assert sleeps == [60.0]

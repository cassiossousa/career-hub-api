"""MCP streamable-HTTP client tests (stubbed HTTP, no network)."""

from __future__ import annotations

import json
from collections.abc import Mapping

import httpx
import pytest

from job_tracker_api.infrastructure.ingestion_http import (
    FetchError,
    PoliteHttpClient,
)
from job_tracker_api.infrastructure.ingestion_mcp import (
    McpError,
    McpSession,
    _rpc_payload,
)

ENDPOINT = "https://mcp.example.com/ats/candidate"


class _FakeHttp(PoliteHttpClient):
    """Serves queued responses in order; records posts for assertions."""

    def __init__(self, responses: list[httpx.Response]) -> None:
        self._responses = list(responses)
        self.posts: list[tuple[str, object, Mapping[str, str] | None]] = []

    def post(
        self,
        url: str,
        payload: object,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        self.posts.append((url, payload, headers))
        if not self._responses:
            raise AssertionError("unexpected extra POST")
        return self._responses.pop(0)


def _initialize_response() -> httpx.Response:
    return httpx.Response(
        200,
        headers={"mcp-session-id": "sess-1"},
        json={"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2025-03-26"}},
    )


def _tool_response(result: dict[str, object]) -> httpx.Response:
    return httpx.Response(
        200,
        json={"jsonrpc": "2.0", "id": 2, "result": result},
    )


def _session(responses: list[httpx.Response]) -> tuple[McpSession, _FakeHttp]:
    http = _FakeHttp([_initialize_response(), httpx.Response(202), *responses])
    return McpSession(http, ENDPOINT), http


def test_rpc_payload_parses_plain_json() -> None:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"ok": True}})
    assert _rpc_payload(body) == {"jsonrpc": "2.0", "id": 1, "result": {"ok": True}}


def test_rpc_payload_extracts_first_sse_data_frame() -> None:
    body = (
        "event: message\n"
        'data: {"jsonrpc":"2.0","id":1,"result":{"vagas":[]}}\n\n'
        "event: message\n"
        'data: {"jsonrpc":"2.0","id":2,"result":{}}\n\n'
    )
    parsed = _rpc_payload(body)
    assert parsed["id"] == 1


def test_rpc_payload_rejects_empty_and_malformed() -> None:
    with pytest.raises(McpError, match=r"^no JSON-RPC data frame in response$"):
        _rpc_payload("event: ping\n\n")
    with pytest.raises(McpError, match="malformed JSON-RPC"):
        _rpc_payload("{not json")


def test_initialize_captures_session_id_and_notifies() -> None:
    session, http = _session([])
    session.initialize()
    methods = [p[1].get("method") if isinstance(p[1], dict) else None for p in http.posts]
    assert methods == ["initialize", "notifications/initialized"]
    # The notification carries the session id learned from initialize.
    assert http.posts[1][2] == {"mcp-session-id": "sess-1"}


def test_initialize_sends_repo_client_info() -> None:
    session, http = _session([])
    session.initialize()
    payload = http.posts[0][1]
    assert isinstance(payload, dict)
    params = payload["params"]
    assert params["clientInfo"] == {"name": "career-hub-api", "version": "0.1"}


def test_call_tool_parses_text_content_json() -> None:
    inner = json.dumps({"vagas": [{"id": 1}]})
    session, _ = _session([_tool_response({"content": [{"type": "text", "text": inner}]})])
    session.initialize()
    result = session.call_tool("buscar_vagas", {"page": 1})
    assert result == {"vagas": [{"id": 1}]}


def test_call_tool_rejects_error_payloads() -> None:
    cases = (
        _tool_response({"content": []}),
        _tool_response({"content": [{"type": "text", "text": "not json"}]}),
        httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": 2, "error": {"code": -1, "message": "boom"}},
        ),
        _tool_response({}),
    )
    for tool_response in cases:
        session, _ = _session([tool_response])
        session.initialize()
        with pytest.raises(McpError):
            session.call_tool("buscar_vagas", {})


def test_post_payload_keys_and_id_sequence() -> None:
    session, http = _session(
        [
            _tool_response({"content": [{"type": "text", "text": "{}"}]}),
            _tool_response({"content": [{"type": "text", "text": "{}"}]}),
        ]
    )
    session.initialize()
    session.call_tool("t1", {})
    session.call_tool("t2", {})
    rpc_posts = [p[1] for p in http.posts if isinstance(p[1], dict) and "id" in p[1]]
    assert [p["id"] for p in rpc_posts] == [1, 2, 3]
    assert all(p[0] == ENDPOINT for p in http.posts)
    first = rpc_posts[0]
    assert first["jsonrpc"] == "2.0"
    assert first["method"] == "initialize"
    assert first["params"] == {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "career-hub-api", "version": "0.1"},
    }
    notification = http.posts[1][1]
    assert notification == {"jsonrpc": "2.0", "method": "notifications/initialized"}
    assert http.posts[0][2] is None
    assert http.posts[1][2] == {"mcp-session-id": "sess-1"}


def test_session_id_only_captured_on_initialize() -> None:
    tool_response = httpx.Response(
        200,
        headers={"mcp-session-id": "other"},
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "result": {"content": [{"type": "text", "text": "{}"}]},
        },
    )
    ok_tool = _tool_response({"content": [{"type": "text", "text": "{}"}]})
    session, http = _session([tool_response, ok_tool])
    session.initialize()
    session.call_tool("t", {})
    # tools/call must not overwrite the session id learned at initialize.
    assert http.posts[-1][2] == {"mcp-session-id": "sess-1"}


def test_call_tool_sends_name_and_arguments() -> None:
    session, http = _session([_tool_response({"content": [{"type": "text", "text": "{}"}]})])
    session.initialize()
    session.call_tool("buscar_vagas", {"page": 1})
    tool_posts = [
        p[1] for p in http.posts if isinstance(p[1], dict) and p[1].get("method") == "tools/call"
    ]
    assert tool_posts[0]["params"] == {
        "name": "buscar_vagas",
        "arguments": {"page": 1},
    }


def test_result_non_dict_raises_no_result_object() -> None:
    session, _ = _session([httpx.Response(200, json={"jsonrpc": "2.0", "id": 2, "result": "nope"})])
    session.initialize()
    with pytest.raises(McpError, match="no result object"):
        session.call_tool("t", {})


def test_notification_fetch_error_is_wrapped() -> None:
    class _FailSecondPost(_FakeHttp):
        def post(
            self,
            url: str,
            payload: object,
            *,
            headers: Mapping[str, str] | None = None,
        ) -> httpx.Response:
            if len(self.posts) == 1:
                self.posts.append((url, payload, headers))
                raise FetchError("POST failed: boom")
            return super().post(url, payload, headers=headers)

    http = _FailSecondPost([_initialize_response()])
    session = McpSession(http, ENDPOINT)
    with pytest.raises(McpError, match="POST failed"):
        session.initialize()


def test_call_tool_rejects_malformed_content_shapes() -> None:
    cases = (
        (_tool_response({"content": "not-a-list"}), "no content"),
        (_tool_response({"content": [42]}), "malformed content"),
        (_tool_response({"content": [{"type": "text", "text": 7}]}), "non-text content"),
        (_tool_response({"content": [{"type": "text"}]}), "non-text content"),
        (_tool_response({"content": [{"type": "text", "text": "not json"}]}), "non-JSON payload"),
    )
    for tool_response, message in cases:
        session, _ = _session([tool_response])
        session.initialize()
        with pytest.raises(McpError, match=message):
            session.call_tool("buscar_vagas", {})


def test_call_tool_error_wins_over_result() -> None:
    error_with_result = httpx.Response(
        200,
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "error": {"code": -1, "message": "boom"},
            "result": {"content": [{"type": "text", "text": "{}"}]},
        },
    )
    session, _ = _session([error_with_result])
    session.initialize()
    with pytest.raises(McpError, match="tools/call failed"):
        session.call_tool("buscar_vagas", {})


def test_fetch_error_is_wrapped_as_mcp_error() -> None:
    class _FailingHttp(_FakeHttp):
        def post(
            self,
            url: str,
            payload: object,
            *,
            headers: Mapping[str, str] | None = None,
        ) -> httpx.Response:
            raise FetchError("POST failed: boom")

    session = McpSession(_FailingHttp([]), ENDPOINT)
    with pytest.raises(McpError, match="POST failed"):
        session.initialize()


def test_sse_payload_skips_done_and_bad_frames() -> None:
    from job_tracker_api.infrastructure.ingestion_mcp import _sse_payload

    done = "data: [DONE]\n"
    bad = "data: {bad json\n"
    good = 'data: {"jsonrpc":"2.0","id":9,"result":{"ok":true}}\n'
    body = done + bad + good
    assert _sse_payload(body) == {"jsonrpc": "2.0", "id": 9, "result": {"ok": True}}
    assert _sse_payload("data: [DONE]\ndata: {bad\n") is None

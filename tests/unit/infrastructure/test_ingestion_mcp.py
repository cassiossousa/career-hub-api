"""MCP streamable-HTTP client tests (stubbed HTTP, no network)."""

from __future__ import annotations

import json
from collections.abc import Mapping

import httpx
import pytest

from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient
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
    with pytest.raises(McpError, match="no JSON-RPC"):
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

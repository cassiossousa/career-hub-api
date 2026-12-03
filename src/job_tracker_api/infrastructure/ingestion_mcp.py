"""Minimal MCP (Model Context Protocol) streamable-HTTP client.

Used for the official public Sólides jobs MCP server
(``https://mcp.solides.com.br/ats/candidate``), which exposes read-only
job-search tools without authentication. The protocol handshake is:

1. ``initialize`` -> response carries an ``mcp-session-id`` header.
2. ``notifications/initialized`` (no id) acknowledges the session.
3. ``tools/call`` returns either plain JSON or ``text/event-stream``
   frames; the tool payload itself is a JSON string inside
   ``result.content[0].text``.
"""

from __future__ import annotations

import json

from job_tracker_api.infrastructure.ingestion_http import (
    FetchError,
    PoliteHttpClient,
)

PROTOCOL_VERSION = "2025-03-26"
_CLIENT_INFO = {"name": "job-tracker-api", "version": "0.1"}

JsonDict = dict[str, object]


class McpError(RuntimeError):
    """Raised when the MCP endpoint returns an error or malformed payload."""


def _sse_payload(response_text: str) -> object:
    """First parseable ``data:`` JSON frame, or None."""
    for line in response_text.splitlines():
        if not line.startswith("data:"):
            continue
        data = line.removeprefix("data:").strip()
        if not data or data == "[DONE]":
            continue
        try:
            return json.loads(data)
        except ValueError:
            continue
    return None


def _rpc_payload(response_text: str) -> JsonDict:
    """Extract the JSON-RPC object from a plain or SSE response body."""
    text = response_text.strip()
    parsed: object
    if text.startswith("{"):
        try:
            parsed = json.loads(text)
        except ValueError as exc:
            raise McpError(f"malformed JSON-RPC response: {exc}") from exc
    else:
        parsed = _sse_payload(response_text)
    if not isinstance(parsed, dict):
        raise McpError("no JSON-RPC data frame in response")
    return parsed


class McpSession:
    """Holds an initialized MCP session and calls tools over it."""

    def __init__(self, http: PoliteHttpClient, endpoint: str) -> None:
        self._http = http
        self._endpoint = endpoint
        self._session_id: str | None = None
        self._next_id = 0

    def _headers(self) -> dict[str, str] | None:
        return {"mcp-session-id": self._session_id} if self._session_id else None

    def _post(self, method: str, params: JsonDict | None = None) -> JsonDict:
        self._next_id += 1
        payload: JsonDict = {
            "jsonrpc": "2.0",
            "id": self._next_id,
            "method": method,
        }
        if params is not None:
            payload["params"] = params
        try:
            response = self._http.post(self._endpoint, payload, headers=self._headers())
        except FetchError as exc:
            raise McpError(str(exc)) from exc
        if method == "initialize":
            self._session_id = response.headers.get("mcp-session-id")
        body = _rpc_payload(response.text)
        error = body.get("error")
        if error is not None:
            raise McpError(f"{method} failed: {error}")
        result = body.get("result")
        if not isinstance(result, dict):
            raise McpError(f"{method} returned no result object")
        return result

    def initialize(self) -> None:
        self._post(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": _CLIENT_INFO,
            },
        )
        # Notification has no id and no result; send it raw.
        notification: JsonDict = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        try:
            self._http.post(self._endpoint, notification, headers=self._headers())
        except FetchError as exc:
            raise McpError(str(exc)) from exc

    def call_tool(self, name: str, arguments: JsonDict) -> object:
        """Call a tool and return its text payload parsed as JSON."""
        result = self._post("tools/call", {"name": name, "arguments": arguments})
        content = result.get("content")
        if not isinstance(content, list) or not content:
            raise McpError(f"tool {name} returned no content")
        first = content[0]
        if not isinstance(first, dict):
            raise McpError(f"tool {name} returned malformed content")
        text = first.get("text")
        if not isinstance(text, str):
            raise McpError(f"tool {name} returned non-text content")
        try:
            return json.loads(text)
        except ValueError as exc:
            raise McpError(f"tool {name} returned non-JSON payload: {exc}") from exc

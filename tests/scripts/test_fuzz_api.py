"""Tests for scripts/fuzz_api.py HTTP helpers and seed client."""

from __future__ import annotations

import http.client
import urllib.request
from unittest.mock import MagicMock

import pytest

from scripts import fuzz_api


class _FakeResponse:
    def __init__(self, status: int = 200, body: bytes = b"{}") -> None:
        self.status = status
        self._body = body

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body


def test_urlopen_returns_http_response(monkeypatch: pytest.MonkeyPatch) -> None:
    resp = MagicMock(spec=http.client.HTTPResponse)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: resp)
    assert fuzz_api._urlopen("http://127.0.0.1:1/", timeout=1) is resp  # noqa: SLF001


def test_urlopen_rejects_non_http_response(monkeypatch: pytest.MonkeyPatch) -> None:
    resp = MagicMock()
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: resp)
    with pytest.raises(OSError, match="unexpected non-HTTP response"):
        fuzz_api._urlopen("http://127.0.0.1:1/", timeout=1)  # noqa: SLF001
    resp.close.assert_called_once()


def test_wait_health_succeeds_on_200(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fuzz_api, "_urlopen", lambda *a, **k: _FakeResponse(200))
    assert fuzz_api._wait_health(12345) is True  # noqa: SLF001


def test_wait_health_url_succeeds_on_200(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fuzz_api, "_urlopen", lambda *a, **k: _FakeResponse(200))
    assert fuzz_api._wait_health_url("http://127.0.0.1:1/api/health") is True  # noqa: SLF001


def test_fuzz_client_request_returns_json(monkeypatch: pytest.MonkeyPatch) -> None:
    client = fuzz_api._FuzzClient("http://127.0.0.1:1", "k" * 32)  # noqa: SLF001
    monkeypatch.setattr(fuzz_api, "_urlopen", lambda *a, **k: _FakeResponse(200, b'{"id": 1}'))
    assert client.request("GET", "/api/x") == {"id": 1}


def test_fuzz_client_request_none_on_http_error_and_transport(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = fuzz_api._FuzzClient("http://127.0.0.1:1", "k" * 32)  # noqa: SLF001
    monkeypatch.setattr(fuzz_api, "_urlopen", lambda *a, **k: _FakeResponse(500))
    assert client.request("POST", "/api/x", {"a": 1}) is None

    def _boom(*args: object, **kwargs: object) -> object:
        raise OSError("down")

    monkeypatch.setattr(fuzz_api, "_urlopen", _boom)
    assert client.request("GET", "/api/x") is None

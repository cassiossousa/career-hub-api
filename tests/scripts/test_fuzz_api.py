"""Tests for scripts/fuzz_api.py HTTP helpers and orchestration."""

from __future__ import annotations

import http.client
import shutil
import subprocess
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


def test_checked_urlopen_returns_http_response(monkeypatch: pytest.MonkeyPatch) -> None:
    resp = MagicMock(spec=http.client.HTTPResponse)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: resp)
    assert fuzz_api.checked_urlopen("http://127.0.0.1:1/", timeout=1) is resp


def test_checked_urlopen_rejects_non_http_response(monkeypatch: pytest.MonkeyPatch) -> None:
    resp = MagicMock()
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: resp)
    with pytest.raises(OSError, match="unexpected non-HTTP response"):
        fuzz_api.checked_urlopen("http://127.0.0.1:1/", timeout=1)
    resp.close.assert_called_once()


def test_wait_for_health_succeeds_on_200(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fuzz_api, "checked_urlopen", lambda *a, **k: _FakeResponse(200))
    assert fuzz_api.wait_for_health(12345) is True


def test_wait_for_health_url_succeeds_on_200(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fuzz_api, "checked_urlopen", lambda *a, **k: _FakeResponse(200))
    assert fuzz_api.wait_for_health_url("http://127.0.0.1:1/api/health") is True


def test_fuzz_client_request_returns_json(monkeypatch: pytest.MonkeyPatch) -> None:
    client = fuzz_api.FuzzClient("http://127.0.0.1:1", "k" * 32)
    monkeypatch.setattr(
        fuzz_api, "checked_urlopen", lambda *a, **k: _FakeResponse(200, b'{"id": 1}')
    )
    assert client.request("GET", "/api/x") == {"id": 1}


def test_fuzz_client_request_none_on_http_error_and_transport(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = fuzz_api.FuzzClient("http://127.0.0.1:1", "k" * 32)
    monkeypatch.setattr(fuzz_api, "checked_urlopen", lambda *a, **k: _FakeResponse(500))
    assert client.request("POST", "/api/x", {"a": 1}) is None

    def _boom(*args: object, **kwargs: object) -> object:
        raise OSError("down")

    monkeypatch.setattr(fuzz_api, "checked_urlopen", _boom)
    assert client.request("GET", "/api/x") is None


def test_external_mode_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("API_KEY", raising=False)
    assert fuzz_api.external_mode("http://127.0.0.1:1") == 2


def test_external_mode_unhealthy_target(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEY", "k" * 32)
    monkeypatch.setattr(fuzz_api, "wait_for_health_url", lambda *a, **k: False)
    assert fuzz_api.external_mode("http://127.0.0.1:1/") == 1


def test_external_mode_runs_schemathesis(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEY", "k" * 32)
    monkeypatch.setattr(fuzz_api, "wait_for_health_url", lambda *a, **k: True)
    seen: dict[str, str] = {}

    def _run(base: str, api_key: str) -> int:
        seen["base"] = base
        seen["key"] = api_key
        return 3

    monkeypatch.setattr(fuzz_api, "run_schemathesis", _run)
    assert fuzz_api.external_mode("http://127.0.0.1:1/") == 3
    assert seen == {"base": "http://127.0.0.1:1", "key": "k" * 32}


class _FakeServer:
    def __init__(self, wait_exc: Exception | None = None) -> None:
        self.wait_exc = wait_exc
        self.terminated = False
        self.killed = False

    def terminate(self) -> None:
        self.terminated = True

    def wait(self, timeout: int) -> int:
        if self.wait_exc is not None:
            raise self.wait_exc
        return 0

    def kill(self) -> None:
        self.killed = True


def _patch_serve(
    monkeypatch: pytest.MonkeyPatch,
    server: _FakeServer,
    healthy: bool,
    schemathesis_rc: int,
) -> None:
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: server)
    monkeypatch.setattr(fuzz_api, "wait_for_health", lambda *a, **k: healthy)
    monkeypatch.setattr(fuzz_api, "seed_fuzz_target", lambda *a, **k: None)
    monkeypatch.setattr(fuzz_api, "run_schemathesis", lambda *a, **k: schemathesis_rc)


def test_serve_and_fuzz_success(monkeypatch: pytest.MonkeyPatch) -> None:
    server = _FakeServer()
    _patch_serve(monkeypatch, server, healthy=True, schemathesis_rc=0)
    assert fuzz_api.serve_and_fuzz(1234, {}) == 0
    assert server.terminated
    assert not server.killed


def test_serve_and_fuzz_unhealthy_target(monkeypatch: pytest.MonkeyPatch) -> None:
    server = _FakeServer()
    _patch_serve(monkeypatch, server, healthy=False, schemathesis_rc=0)
    assert fuzz_api.serve_and_fuzz(1234, {}) == 1
    assert server.terminated


def test_serve_and_fuzz_kills_server_on_wait_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    server = _FakeServer(wait_exc=subprocess.TimeoutExpired(cmd="uvicorn", timeout=15))
    _patch_serve(monkeypatch, server, healthy=True, schemathesis_rc=0)
    assert fuzz_api.serve_and_fuzz(1234, {}) == 0
    assert server.killed


def test_ephemeral_mode_requires_docker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda *a, **k: None)
    assert fuzz_api.ephemeral_mode() == 2


def test_ephemeral_mode_runs_pipeline(monkeypatch: pytest.MonkeyPatch) -> None:
    postgres = MagicMock()
    postgres.get_connection_url.return_value = "postgres://u:p@h/db"
    postgres_cm = MagicMock()
    postgres_cm.__enter__.return_value = postgres
    postgres_cm.__exit__.return_value = False
    monkeypatch.setattr(shutil, "which", lambda *a, **k: "/usr/bin/docker")
    monkeypatch.setattr(fuzz_api, "PostgresContainer", lambda *a, **k: postgres_cm)
    monkeypatch.setattr(fuzz_api, "plain_postgres_url", lambda url: "postgres://plain")
    monkeypatch.setattr(fuzz_api, "fuzz_env", lambda db, key: {"DATABASE_URL": db})
    monkeypatch.setattr(fuzz_api, "upgrade_db", lambda env: 0)
    monkeypatch.setattr(fuzz_api, "_free_port", lambda: 4321)
    monkeypatch.setattr(fuzz_api, "serve_and_fuzz", lambda port, env: 7)
    assert fuzz_api.ephemeral_mode() == 7


def test_ephemeral_mode_returns_upgrade_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    postgres = MagicMock()
    postgres.get_connection_url.return_value = "postgres://u:p@h/db"
    postgres_cm = MagicMock()
    postgres_cm.__enter__.return_value = postgres
    postgres_cm.__exit__.return_value = False
    monkeypatch.setattr(shutil, "which", lambda *a, **k: "/usr/bin/docker")
    monkeypatch.setattr(fuzz_api, "PostgresContainer", lambda *a, **k: postgres_cm)
    monkeypatch.setattr(fuzz_api, "plain_postgres_url", lambda url: "postgres://plain")
    monkeypatch.setattr(fuzz_api, "fuzz_env", lambda db, key: {})
    monkeypatch.setattr(fuzz_api, "upgrade_db", lambda env: 1)
    monkeypatch.setattr(fuzz_api, "_free_port", lambda: 4321)
    monkeypatch.setattr(
        fuzz_api,
        "serve_and_fuzz",
        lambda *a, **k: pytest.fail("serve must not run after upgrade failure"),
    )
    assert fuzz_api.ephemeral_mode() == 1


def test_main_dispatches_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["fuzz_api.py", "--base-url", "http://127.0.0.1:8000"])
    monkeypatch.setattr(fuzz_api, "external_mode", lambda url: 5)
    assert fuzz_api.main() == 5


def test_main_dispatches_ephemeral(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["fuzz_api.py"])
    monkeypatch.setattr(fuzz_api, "ephemeral_mode", lambda: 6)
    assert fuzz_api.main() == 6

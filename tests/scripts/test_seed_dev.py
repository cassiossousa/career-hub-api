"""Tests for scripts/seed_dev.py — the local apply-fill seeder."""

from __future__ import annotations

import json
import runpy
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from scripts import seed_dev

API_KEY = "k" * 40
SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "seed_dev.py"
Response = dict[str, object] | Callable[[str], dict[str, object]]
Call = Callable[[str, str, dict[str, object] | None], Response]


def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEY", API_KEY)
    monkeypatch.delenv("API_URL", raising=False)
    monkeypatch.setattr("sys.argv", ["seed_dev.py"])


class _FakeApi:
    """Scripted ``call`` stand-in: longest-prefix match on ``METHOD path``."""

    def __init__(self, responses: dict[str, Response]) -> None:
        self._responses = responses
        self.calls: list[tuple[str, str]] = []

    def __call__(
        self, method: str, path: str, payload: dict[str, object] | None = None
    ) -> dict[str, object]:
        self.calls.append((method, path))
        target = f"{method} {path}"
        for prefix in sorted(self._responses, key=len, reverse=True):
            if target.startswith(prefix):
                response = self._responses[prefix]
                if callable(response):
                    return response(path)
                return response
        raise AssertionError(f"unexpected call {method} {path}")


def _run_statuses(*statuses: str) -> Callable[[str], dict[str, object]]:
    queue = list(statuses)

    def respond(path: str) -> dict[str, object]:
        if "/fill-plan" in path:
            return {
                "applyUrl": "https://perfil.vagas.solides.com.br/curriculo?vacancyId=1",
                "slots": {"email": "a@b.c"},
            }
        status = queue.pop(0) if queue else "ready_for_review"
        return {"id": 1, "status": status}

    return respond


def _base_responses(run_get: Response) -> dict[str, Response]:
    return {
        "PUT /api/portfolio": {},
        "PUT /api/facts/": {},
        "POST /api/jobs": {"id": 7},
        "POST /api/applications/9/apply": {"id": 1, "status": "queued"},
        "POST /api/applications": {"id": 9},
        "GET /api/apply-runs/1": run_get,
        "PATCH /api/apply-runs/1": {"id": 1, "status": "awaiting_fill"},
    }


def _fake_http(
    monkeypatch: pytest.MonkeyPatch, handler: Callable[[str, str], _FakeResponse]
) -> None:
    monkeypatch.setattr(httpx, "request", handler)


def test_main_drives_run_to_awaiting_fill(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _env(monkeypatch)
    api = _FakeApi(_base_responses(_run_statuses("queued", "ready_for_review")))
    monkeypatch.setattr(seed_dev, "call", api)
    monkeypatch.setattr("time.sleep", lambda _s: None)

    assert seed_dev.main() == 0
    paths = [path for _, path in api.calls]
    assert paths[0] == "/api/portfolio"
    assert "/api/jobs" in paths
    assert "/api/applications/9/apply" in paths
    assert ("PATCH", "/api/apply-runs/1") in api.calls
    assert "awaiting_fill" in capsys.readouterr().out


def test_main_exits_when_run_parks_elsewhere(monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch)
    api = _FakeApi(_base_responses({"id": 1, "status": "failed"}))
    monkeypatch.setattr(seed_dev, "call", api)
    monkeypatch.setattr("time.sleep", lambda _s: None)

    with pytest.raises(SystemExit):
        seed_dev.main()


def test_main_exits_when_worker_never_finishes(monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch)
    monkeypatch.setattr(seed_dev, "TIMEOUT", -1.0)
    api = _FakeApi(_base_responses({"id": 1, "status": "queued"}))
    monkeypatch.setattr(seed_dev, "call", api)

    with pytest.raises(SystemExit):
        seed_dev.main()


def test_main_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.setattr("sys.argv", ["seed_dev.py"])
    with pytest.raises(SystemExit):
        seed_dev.main()


class _FakeResponse:
    def __init__(self, status_code: int = 200, body: bytes = b'{"id": 1}') -> None:
        self.status_code = status_code
        self.content = body
        self.text = body.decode()

    def json(self) -> object:
        return json.loads(self.content) if self.content else {}


def test_call_returns_parsed_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEY", API_KEY)
    seen: dict[str, object] = {}

    def fake_request(method: str, url: str, **kwargs: object) -> _FakeResponse:
        seen["method"] = method
        seen["url"] = url
        seen["auth"] = kwargs.get("headers")
        return _FakeResponse(body=b'{"ok": true}')

    _fake_http(monkeypatch, fake_request)
    assert seed_dev.call("GET", "/api/jobs") == {"ok": True}
    assert seen["url"] == "http://localhost:8000/api/jobs"
    assert seen["auth"] == {"Authorization": f"Bearer {API_KEY}"}


def test_call_returns_empty_dict_on_empty_body(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEY", API_KEY)
    _fake_http(monkeypatch, lambda *a, **k: _FakeResponse(body=b""))
    assert seed_dev.call("DELETE", "/api/facts/x") == {}


def test_call_surfaces_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEY", API_KEY)
    _fake_http(
        monkeypatch,
        lambda *a, **k: _FakeResponse(status_code=401, body=b'{"error":{}}'),
    )
    with pytest.raises(SystemExit):
        seed_dev.call("GET", "/api/jobs")


def test_call_reports_unreachable_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEY", API_KEY)

    def fake_request(*a: object, **k: object) -> _FakeResponse:
        raise httpx.ConnectError("connection refused")

    _fake_http(monkeypatch, fake_request)
    with pytest.raises(SystemExit):
        seed_dev.call("GET", "/api/jobs")


def test_main_guard_runs_script(monkeypatch: pytest.MonkeyPatch) -> None:
    """``python scripts/seed_dev.py`` end-to-end against a fake transport."""
    _env(monkeypatch)
    bodies = {
        ("GET", "/api/apply-runs/1"): b'{"id": 1, "status": "ready_for_review"}',
        ("GET", "/api/apply-runs/1/fill-plan"): (
            b'{"applyUrl": "https://x", "slots": {"email": "a@b.c"}}'
        ),
        ("POST", "/api/jobs"): b'{"id": 7}',
        ("POST", "/api/applications"): b'{"id": 9}',
        ("POST", "/api/applications/9/apply"): b'{"id": 1, "status": "queued"}',
    }

    def fake_request(method: str, url: str, **kwargs: object) -> _FakeResponse:
        path = url.removeprefix("http://localhost:8000")
        if (method, path) in bodies:
            return _FakeResponse(body=bodies[(method, path)])
        return _FakeResponse(body=b"{}")

    _fake_http(monkeypatch, fake_request)
    with pytest.raises(SystemExit) as excinfo:
        runpy.run_path(str(SCRIPT_PATH), run_name="__main__")
    assert excinfo.value.code == 0

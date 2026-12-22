"""Tests for scripts/seed_dev.py — the local apply-fill seeder."""

from __future__ import annotations

import email.message
import io
import urllib.error
import urllib.request
from collections.abc import Callable

import pytest

from scripts import seed_dev

API_KEY = "k" * 40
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


def test_main_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.setattr("sys.argv", ["seed_dev.py"])
    with pytest.raises(SystemExit):
        seed_dev.main()


def test_call_surfaces_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEY", API_KEY)

    def fake_urlopen(req: urllib.request.Request, timeout: int) -> io.BytesIO:
        raise urllib.error.HTTPError(
            req.full_url,
            401,
            "unauthorized",
            hdrs=email.message.Message(),
            fp=io.BytesIO(b'{"error":{}}'),
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(SystemExit):
        seed_dev.call("GET", "/api/jobs")


def test_call_reports_unreachable_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEY", API_KEY)

    def fake_urlopen(req: urllib.request.Request, timeout: int) -> io.BytesIO:
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(SystemExit):
        seed_dev.call("GET", "/api/jobs")

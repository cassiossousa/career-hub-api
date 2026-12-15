"""Tests for the pure helpers in scripts/audit_deep.py."""

from __future__ import annotations

import email.message
import io
import json
import subprocess
import time
import urllib.error
import urllib.request

import pytest

from scripts import audit_deep
from scripts.audit_deep import _jobs_smoke, _probe_checks, _stack_checks, _tally


def test_json_body_encodes_utf8() -> None:
    body = audit_deep.json_body({"name": "café", "n": 1})
    assert json.loads(body) == {"name": "café", "n": 1}
    assert isinstance(body, bytes)


def test_tally_counts_failures() -> None:
    assert _tally(True) == 0
    assert _tally(False) == 1


def test_check_prints_pass_and_returns_true(capsys: pytest.CaptureFixture[str]) -> None:
    assert audit_deep.check("probe", True, "detail") is True
    out = capsys.readouterr().out
    assert "PASS probe" in out
    assert "detail" in out


def test_check_prints_fail_and_returns_false(capsys: pytest.CaptureFixture[str]) -> None:
    assert audit_deep.check("probe", False) is False
    out = capsys.readouterr().out
    assert "FAIL probe" in out


def test_teardown_skips_when_keep_up_set(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("AUDIT_DEEP_KEEP_UP", "1")
    calls: list[tuple[str, ...]] = []

    def fake_compose(*args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(audit_deep, "compose", fake_compose)
    audit_deep.teardown()
    assert calls == []
    assert "teardown skipped" in capsys.readouterr().out


def test_teardown_composes_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AUDIT_DEEP_KEEP_UP", raising=False)
    calls: list[tuple[str, ...]] = []

    def fake_compose(*args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(audit_deep, "compose", fake_compose)
    audit_deep.teardown()
    assert calls == [("down", "-v")]


def _fake_response(status: int, payload: dict[str, object] | None = None) -> object:
    class _Resp:
        def __init__(self) -> None:
            self.status = status
            self.headers = {"Content-Type": "application/json"}

        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps(payload or {}).encode()

    return _Resp()


class TestHttpRequest:
    def test_success_returns_status_headers_body(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen: dict[str, object] = {}

        def fake_urlopen(req: object, timeout: int) -> object:
            seen["req"] = req
            seen["timeout"] = timeout
            return _fake_response(200, {"ok": True})

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        status, headers, body = audit_deep.http_request("GET", "/api/health", headers={"X": "y"})
        assert status == 200
        assert headers["Content-Type"] == "application/json"
        assert json.loads(body) == {"ok": True}
        assert seen["timeout"] == 10

    def test_http_error_returns_code_and_body(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_urlopen(req: object, timeout: int) -> object:
            raise urllib.error.HTTPError(
                "http://x",
                404,
                "not found",
                email.message.Message(),
                io.BytesIO(b'{"error": {}}'),
            )

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        status, _headers, body = audit_deep.http_request("GET", "/api/nope")
        assert status == 404
        assert json.loads(body) == {"error": {}}


class TestComposeWrappers:
    def test_compose_exec_pins_api_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[dict[str, object]] = []

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            calls.append({"cmd": cmd, **kwargs})
            return subprocess.CompletedProcess(cmd, 0, "", "")

        monkeypatch.setattr(subprocess, "run", fake_run)
        audit_deep.compose_exec("db", "psql")
        cmd = calls[0]["cmd"]
        assert isinstance(cmd, list)
        assert cmd[:5] == ["docker", "compose", "--env-file", ".env.example", "exec"]
        env = calls[0]["env"]
        assert isinstance(env, dict)
        assert env["API_KEY"] == audit_deep.API_KEY

    def test_compose_passes_check_flag(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen: dict[str, object] = {}

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            seen.update(kwargs)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        monkeypatch.setattr(subprocess, "run", fake_run)
        audit_deep.compose("config", "-q", check=False)
        assert seen["check"] is False


class TestWaitForHealth:
    def test_returns_true_on_200(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(audit_deep, "http_request", lambda *a, **k: (200, {}, b"{}"))
        assert audit_deep.wait_for_health() is True

    def test_returns_false_after_timeout(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(audit_deep, "HEALTH_TIMEOUT", 0)
        monkeypatch.setattr(audit_deep, "http_request", lambda *a, **k: (503, {}, b"{}"))
        monkeypatch.setattr(time, "sleep", lambda s: None)
        assert audit_deep.wait_for_health() is False

    def test_oserror_is_retried(self, monkeypatch: pytest.MonkeyPatch) -> None:
        responses: list[OSError | tuple[int, dict[str, str], bytes]] = [
            OSError("refused"),
            (200, {}, b"{}"),
        ]

        def flaky(*a: object, **k: object) -> tuple[int, dict[str, str], bytes]:
            item = responses.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        monkeypatch.setattr(audit_deep, "http_request", flaky)
        monkeypatch.setattr(time, "sleep", lambda s: None)
        assert audit_deep.wait_for_health() is True


class _Http:
    """Scripted http_request: maps (method, path-prefix) -> queued responses."""

    def __init__(self, script: dict[tuple[str, str], list[tuple[int, dict[str, object]]]]) -> None:
        self.script = script
        self.calls: list[tuple[str, str]] = []

    def __call__(
        self, method: str, path: str, **kwargs: object
    ) -> tuple[int, dict[str, str], bytes]:
        self.calls.append((method, path))
        for (m, prefix), responses in self.script.items():
            if m == method and path.startswith(prefix):
                status, payload = responses.pop(0)
                return status, {}, json.dumps(payload).encode()
        return 500, {}, b"{}"


class TestProbeChecks:
    def _probe(self, http: _Http, monkeypatch: pytest.MonkeyPatch) -> int:
        monkeypatch.setattr(audit_deep, "http_request", http)
        return _probe_checks()

    def test_all_probes_pass(self, monkeypatch: pytest.MonkeyPatch) -> None:
        http = _Http(
            {
                ("GET", "/api/health"): [(200, {"status": "ok"})],
                ("GET", "/api/readyz"): [(200, {})],
                ("GET", "/api/nope"): [(404, {"error": {"code": "not_found"}})],
            }
        )
        assert self._probe(http, monkeypatch) == 0

    def test_probe_failures_count(self, monkeypatch: pytest.MonkeyPatch) -> None:
        http = _Http(
            {
                ("GET", "/api/health"): [(500, {})],
                ("GET", "/api/readyz"): [(503, {})],
                ("GET", "/api/nope"): [(200, {})],
            }
        )
        assert self._probe(http, monkeypatch) == 3


class TestJobsSmoke:
    def test_happy_path_returns_job_id(self, monkeypatch: pytest.MonkeyPatch) -> None:
        http = _Http(
            {
                ("POST", "/api/jobs"): [(201, {"id": 42}), (409, {})],
                ("GET", "/api/jobs"): [(200, {"total": 1})],
            }
        )
        monkeypatch.setattr(audit_deep, "http_request", http)
        failures, job_id = _jobs_smoke({"Authorization": "x"}, {"Content-Type": "application/json"})
        assert failures == 0
        assert job_id == 42

    def test_non_int_id_and_failures_counted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        http = _Http(
            {
                ("POST", "/api/jobs"): [(500, {"id": "not-int"}), (200, {})],
                ("GET", "/api/jobs"): [(200, {"total": 0})],
            }
        )
        monkeypatch.setattr(audit_deep, "http_request", http)
        failures, job_id = _jobs_smoke({}, {})
        assert failures == 3
        assert job_id is None


class TestResumeSmoke:
    def _lifecycle_http(self) -> _Http:
        return _Http(
            {
                ("PUT", "/api/portfolio"): [(200, {})],
                ("POST", "/api/applications"): [(201, {"id": 7})],
                ("PUT", "/api/applications/7/resume"): [
                    (200, {}),
                    (409, {"error": {"code": "resume_locked"}}),
                ],
                ("GET", "/api/applications/7/resume"): [(200, {"summary": "s"})],
                ("PATCH", "/api/applications/7"): [(200, {})],
            }
        )

    def test_full_lifecycle_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(audit_deep, "http_request", self._lifecycle_http())
        assert audit_deep.resume_smoke({}, {}, 1) == 0

    def test_prereq_failure_still_counts(self, monkeypatch: pytest.MonkeyPatch) -> None:
        http = _Http(
            {
                ("PUT", "/api/portfolio"): [(500, {})],
                ("POST", "/api/applications"): [(400, {})],
            }
        )
        monkeypatch.setattr(audit_deep, "http_request", http)
        # app_id is None -> resume calls hit /applications/None paths and fail.
        assert audit_deep.resume_smoke({}, {}, None) > 0

    def test_api_smoke_aggregates(self, monkeypatch: pytest.MonkeyPatch) -> None:
        http = _Http(
            {
                ("GET", "/api/health"): [(200, {"status": "ok"})],
                ("GET", "/api/readyz"): [(200, {})],
                ("GET", "/api/nope"): [(404, {"error": {"code": "not_found"}})],
                ("POST", "/api/jobs"): [(201, {"id": 1}), (409, {})],
                ("GET", "/api/jobs"): [(200, {"total": 1})],
                ("PUT", "/api/portfolio"): [(200, {})],
                ("POST", "/api/applications"): [(201, {"id": 2})],
                ("PUT", "/api/applications/2/resume"): [
                    (200, {}),
                    (409, {"error": {"code": "resume_locked"}}),
                ],
                ("GET", "/api/applications/2/resume"): [(200, {"summary": "s"})],
                ("PATCH", "/api/applications/2"): [(200, {})],
            }
        )
        monkeypatch.setattr(audit_deep, "http_request", http)
        monkeypatch.setattr(audit_deep, "auth_headers", lambda: ({}, {}))
        assert audit_deep.api_smoke() == 0


class TestDeployConfigChecks:
    def test_real_repo_config_passes(self) -> None:
        assert audit_deep.deploy_config_checks() == 0


class TestRestoreDrill:
    def test_dump_failure_returns_false(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[tuple[str, ...]] = []

        def fake_exec(*args: str) -> subprocess.CompletedProcess[str]:
            calls.append(args)
            return subprocess.CompletedProcess(list(args), 1, "", "boom")

        monkeypatch.setattr(audit_deep, "compose_exec", fake_exec)
        assert audit_deep.restore_drill() is False
        assert len(calls) == 1  # stops before wipe/restore

    def test_wipe_failure_returns_false(self, monkeypatch: pytest.MonkeyPatch) -> None:
        results = iter(
            [
                subprocess.CompletedProcess([], 0, "", ""),
                subprocess.CompletedProcess([], 1, "", "wipe boom"),
                subprocess.CompletedProcess([], 0, "", ""),
            ]
        )
        monkeypatch.setattr(audit_deep, "compose_exec", lambda *a: next(results))
        assert audit_deep.restore_drill() is False

    def test_success_verifies_via_health(self, monkeypatch: pytest.MonkeyPatch) -> None:
        ok = subprocess.CompletedProcess[str]([], 0, "", "")
        monkeypatch.setattr(audit_deep, "compose_exec", lambda *a: ok)
        monkeypatch.setattr(audit_deep, "http_request", lambda *a, **k: (200, {}, b"{}"))
        assert audit_deep.restore_drill() is True


class TestMigrationDriftCheck:
    def test_pass_and_fail_paths(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **k: subprocess.CompletedProcess([], 0, "ok", ""),
        )
        assert audit_deep.migration_drift_check() is True
        assert "PASS alembic drift" in capsys.readouterr().out

        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **k: subprocess.CompletedProcess([], 1, "bad", "err"),
        )
        assert audit_deep.migration_drift_check() is False
        assert "FAIL alembic drift" in capsys.readouterr().out


class TestAuthHeaders:
    def test_headers_include_bearer_and_json(self) -> None:
        auth, json_headers = audit_deep.auth_headers()
        assert auth["Authorization"] == f"Bearer {audit_deep.API_KEY}"
        assert json_headers["Content-Type"] == "application/json"
        assert json_headers["Authorization"] == auth["Authorization"]


class TestStackChecks:
    def test_aggregates_all_check_groups(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[str] = []

        def record(name: str, result: object) -> object:
            calls.append(name)
            return result

        monkeypatch.setattr(audit_deep, "wait_for_health", lambda: record("health", True))
        monkeypatch.setattr(audit_deep, "api_smoke", lambda: record("api", 0))
        monkeypatch.setattr(audit_deep, "deploy_config_checks", lambda: record("deploy", 0))
        monkeypatch.setattr(audit_deep, "restore_drill", lambda: record("restore", True))
        monkeypatch.setattr(audit_deep, "migration_drift_check", lambda: record("drift", True))
        assert _stack_checks() == 0
        assert calls == ["health", "api", "deploy", "restore", "drift"]

    def test_unhealthy_stack_counts_failure(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(audit_deep, "wait_for_health", lambda: False)
        monkeypatch.setattr(audit_deep, "api_smoke", lambda: 0)
        monkeypatch.setattr(audit_deep, "deploy_config_checks", lambda: 0)
        monkeypatch.setattr(audit_deep, "restore_drill", lambda: True)
        monkeypatch.setattr(audit_deep, "migration_drift_check", lambda: True)
        assert _stack_checks() == 1


class TestMain:
    def _compose_ok(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            audit_deep,
            "compose",
            lambda *a, **k: subprocess.CompletedProcess(list(a), 0, "", ""),
        )

    def test_pass_path(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self._compose_ok(monkeypatch)
        monkeypatch.setattr(audit_deep, "_stack_checks", lambda: 0)
        monkeypatch.setattr(audit_deep, "teardown", lambda: None)
        assert audit_deep.main() == 0
        assert "audit_deep PASSED" in capsys.readouterr().out

    def test_compose_up_failure_short_circuits(self, monkeypatch: pytest.MonkeyPatch) -> None:
        results = iter(
            [
                subprocess.CompletedProcess(["config"], 0, "", ""),
                subprocess.CompletedProcess(["up"], 1, "", "boom"),
                subprocess.CompletedProcess(["down"], 0, "", ""),
            ]
        )
        monkeypatch.setattr(audit_deep, "compose", lambda *a, **k: next(results))
        monkeypatch.setattr(audit_deep, "_stack_checks", lambda: 0)
        assert audit_deep.main() == 1

    def test_stack_failures_return_one(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self._compose_ok(monkeypatch)
        monkeypatch.setattr(audit_deep, "_stack_checks", lambda: 2)
        monkeypatch.setattr(audit_deep, "teardown", lambda: None)
        assert audit_deep.main() == 1
        assert "audit_deep FAILED" in capsys.readouterr().err

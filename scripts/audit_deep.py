#!/usr/bin/env python3
"""Deep post-generation audit: Docker/Compose smoke + deploy-config checks.

Requires Docker. Brings the stack up from .env.example, polls health, runs an
authenticated API round-trip, validates render.yaml, then tears down.
Set AUDIT_DEEP_KEEP_UP=1 to leave the compose stack (and its volumes) running.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "http://127.0.0.1:8000"
API_KEY = "audit-deep-smoke-key-0123456789abcdef012345"
HEALTH_TIMEOUT = 240


def _http(
    method: str, path: str, *, headers: dict[str, str] | None = None, body: bytes | None = None
) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(  # noqa: S310 - localhost smoke target only
        BASE_URL + path, data=body, method=method, headers=headers or {}
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def _compose_exec(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["API_KEY"] = API_KEY
    return subprocess.run(
        ["docker", "compose", "--env-file", ".env.example", "exec", "-T", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )


def _compose(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    # Pin the smoke key so the API container and the audit client agree,
    # regardless of the developer's local .env.
    env["API_KEY"] = API_KEY
    return subprocess.run(
        ["docker", "compose", "--env-file", ".env.example", *args],
        cwd=ROOT,
        env=env,
        check=check,
        capture_output=True,
        text=True,
    )


def _wait_for_health() -> bool:
    deadline = time.monotonic() + HEALTH_TIMEOUT
    while time.monotonic() < deadline:
        try:
            status, _, _ = _http("GET", "/api/health")
            if status == 200:
                return True
        except OSError:
            pass
        time.sleep(3)
    return False


def _check(name: str, ok: bool, detail: str = "") -> bool:
    print(f"  {'PASS' if ok else 'FAIL'} {name}" + (f" — {detail}" if detail else ""))
    return ok


def main() -> int:
    failures = 0

    print("== compose config ==")
    result = _compose("config", "-q", check=False)
    failures += (
        0
        if _check("docker compose config", result.returncode == 0, result.stderr.strip()[:300])
        else 1
    )

    print("== compose up --build -d ==")
    result = _compose("up", "--build", "-d", check=False)
    if not _check("compose up", result.returncode == 0, result.stderr.strip()[:300]):
        _compose("down", "-v", check=False)
        return 1

    try:
        print("== health poll ==")
        if not _check("health endpoint", _wait_for_health()):
            failures += 1

        print("== API smoke ==")
        status, _, body = _http("GET", "/api/health")
        ok = status == 200 and json.loads(body).get("status") == "ok"
        failures += 0 if _check("public health", ok) else 1

        status, _, _ = _http("GET", "/api/readyz")
        failures += 0 if _check("readiness endpoint (200)", status == 200) else 1

        status, _, body = _http("GET", "/api/nope", headers={"Authorization": f"Bearer {API_KEY}"})
        ok = status == 404 and json.loads(body).get("error", {}).get("code") == "not_found"
        failures += 0 if _check("unknown route returns 404 envelope", ok) else 1

        auth = {"Authorization": f"Bearer {API_KEY}"}
        json_headers = {**auth, "Content-Type": "application/json"}
        # Unique URL per run: AUDIT_DEEP_KEEP_UP=1 leaves volumes alive, so a
        # fixed URL would 409 on re-runs instead of exercising the 201 path.
        job_payload = {
            "source": "manual",
            "url": f"https://audit.example.com/job/{uuid.uuid4().hex[:12]}",
            "title": "Audit Job",
            "company": "AuditCo",
            "location": "Salvador",
            "area": "backend",
            "level": "mid",
        }
        job_body = json.dumps(job_payload).encode("utf-8")
        status, _, _ = _http("POST", "/api/jobs", headers=json_headers, body=job_body)
        failures += 0 if _check("authenticated POST /api/jobs", status == 201) else 1
        status, _, _ = _http("POST", "/api/jobs", headers=json_headers, body=job_body)
        failures += 0 if _check("duplicate job returns 409", status == 409) else 1
        status, _, body = _http("GET", "/api/jobs", headers=auth)
        ok = status == 200 and json.loads(body).get("total", 0) >= 1
        failures += 0 if _check("authenticated GET /api/jobs", ok) else 1

        print("== deploy config ==")
        render = (ROOT / "render.yaml").read_text(encoding="utf-8")
        has_migrate = "preDeployCommand" in render and "alembic upgrade head" in render
        failures += 0 if _check("render.yaml has preDeployCommand", has_migrate) else 1
        failures += (
            0
            if _check("render.yaml marks API_KEY secret (sync: false)", "sync: false" in render)
            else 1
        )
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        failures += (
            0 if _check("Dockerfile uses locked uv sync", "uv sync --locked" in dockerfile) else 1
        )
        no_flask = "gunicorn" not in dockerfile and "flask" not in dockerfile.lower()
        failures += 0 if _check("no Flask/gunicorn leftovers in Dockerfile", no_flask) else 1
        for gone in ("app.py", "requirements.txt", "schema.sql"):
            failures += 0 if _check(f"{gone} removed", not (ROOT / gone).exists()) else 1

        print("== restore drill ==")
        # Prove backup/restore actually works: dump -> wipe schema -> restore ->
        # verify via the API. Runs entirely inside the throwaway audit volume.
        drill_ok = True
        # /drill.dump lives inside the ephemeral db container, not the host.
        dump = _compose_exec(
            "db", "pg_dump", "-U", "postgres", "-Fc", "-f", "/drill.dump", "job_tracker"
        )
        if dump.returncode != 0:
            drill_ok = False
            print(f"  pg_dump failed: {dump.stderr.strip()[:300]}")
        if drill_ok:
            wipe = _compose_exec(
                "db",
                "psql",
                "-U",
                "postgres",
                "-d",
                "job_tracker",
                "-c",
                "DROP SCHEMA public CASCADE; CREATE SCHEMA public;",
            )
            restore = _compose_exec(
                "db",
                "pg_restore",
                "-U",
                "postgres",
                "-d",
                "job_tracker",
                "--no-owner",
                "/drill.dump",
            )
            if wipe.returncode != 0 or restore.returncode != 0:
                drill_ok = False
                print(
                    f"  wipe/restore failed: {wipe.stderr.strip()[:200]} / "
                    f"{restore.stderr.strip()[:200]}"
                )
        if drill_ok:
            status, _, _ = _http("GET", "/api/readyz")
            drill_ok = status == 200
        failures += 0 if _check("pg_dump/restore round-trip preserves schema", drill_ok) else 1

        print("== migration drift ==")
        drift = subprocess.run(
            [sys.executable, "scripts/check_migration_drift.py"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=600,
        )
        drift_ok = drift.returncode == 0
        if drift_ok:
            print("  PASS alembic drift check")
        else:
            detail = (drift.stdout + drift.stderr)[:2000]
            print("  FAIL alembic drift check")
            print(detail)
        failures += 0 if drift_ok else 1
    finally:
        _teardown()

    if failures:
        print(f"\naudit_deep FAILED ({failures} check(s))", file=sys.stderr)
        return 1
    print("\naudit_deep PASSED")
    return 0


def _teardown() -> None:
    if os.environ.get("AUDIT_DEEP_KEEP_UP") == "1":
        print("== teardown skipped (AUDIT_DEEP_KEEP_UP=1) ==")
        return
    print("== teardown ==")
    _compose("down", "-v", check=False)


if __name__ == "__main__":
    raise SystemExit(main())

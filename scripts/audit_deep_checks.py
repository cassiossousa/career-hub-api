"""Check blocks for the deep audit: resume lifecycle, deploy config, drills."""

from __future__ import annotations

import json
import subprocess
import sys
import uuid

from scripts.audit_deep_lib import (
    API_KEY,
    ROOT,
    check,
    compose_exec,
    http_request,
    json_body,
)


def _tally(ok: bool) -> int:
    return int(not ok)


def _probe_checks() -> int:
    """Public health, readiness, and 404-envelope probes."""
    failures = 0
    status, _, body = http_request("GET", "/api/health")
    ok = status == 200 and json.loads(body).get("status") == "ok"
    failures += _tally(check("public health", ok))
    status, _, _ = http_request("GET", "/api/readyz")
    failures += _tally(check("readiness endpoint (200)", status == 200))
    status, _, body = http_request(
        "GET", "/api/nope", headers={"Authorization": f"Bearer {API_KEY}"}
    )
    ok = status == 404 and json.loads(body).get("error", {}).get("code") == "not_found"
    failures += _tally(check("unknown route returns 404 envelope", ok))
    return failures


def _jobs_smoke(auth: dict[str, str], json_headers: dict[str, str]) -> tuple[int, int | None]:
    """POST a unique job, assert 201 + 409 dedup + list; return job id."""
    failures = 0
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
    job_body = json_body(job_payload)
    status, _, body = http_request("POST", "/api/jobs", headers=json_headers, body=job_body)
    raw_job_id = json.loads(body).get("id") if status == 201 else None
    job_id = raw_job_id if isinstance(raw_job_id, int) else None
    failures += _tally(check("authenticated POST /api/jobs", status == 201))
    status, _, _ = http_request("POST", "/api/jobs", headers=json_headers, body=job_body)
    failures += _tally(check("duplicate job returns 409", status == 409))
    status, _, body = http_request("GET", "/api/jobs", headers=auth)
    ok = status == 200 and json.loads(body).get("total", 0) >= 1
    failures += _tally(check("authenticated GET /api/jobs", ok))
    return failures, job_id


def api_smoke() -> int:
    """Probe endpoints, job round-trip, and the resume lifecycle."""
    failures = _probe_checks()
    auth, json_headers = auth_headers()
    job_failures, job_id = _jobs_smoke(auth, json_headers)
    return failures + job_failures + resume_smoke(json_headers, auth, job_id)


def resume_smoke(json_headers: dict[str, str], auth: dict[str, str], job_id: int | None) -> int:
    """Exercise the resume lifecycle: upsert -> read -> submit -> lock."""
    failures, app_id = _resume_prereqs(json_headers, job_id)
    resume_body = json_body(_RESUME_DOC)
    status, _, _ = http_request(
        "PUT",
        f"/api/applications/{app_id}/resume",
        headers=json_headers,
        body=resume_body,
    )
    failures += _tally(check("PUT application resume", status == 200))
    status, _, resume_resp = http_request("GET", f"/api/applications/{app_id}/resume", headers=auth)
    ok = status == 200 and bool(json.loads(resume_resp).get("summary"))
    failures += _tally(check("GET application resume", ok))
    status, _, _ = http_request(
        "PATCH",
        f"/api/applications/{app_id}",
        headers=json_headers,
        body=json_body({"status": "applied"}),
    )
    failures += _tally(check("submit application", status == 200))
    status, _, locked = http_request(
        "PUT",
        f"/api/applications/{app_id}/resume",
        headers=json_headers,
        body=resume_body,
    )
    ok = status == 409 and json.loads(locked).get("error", {}).get("code") == "resume_locked"
    failures += _tally(check("submitted resume locked (409)", ok))
    return failures


_PORTFOLIO_BODY = {
    "locale": "en",
    "basics": {
        "fullName": "Audit User",
        "headline": "Engineer",
        "subtitle": "Builds things",
        "location": "BR",
    },
}

_RESUME_DOC = {
    "locale": "en",
    "summary": "Audit resume summary",
    "basics": _PORTFOLIO_BODY["basics"],
}


def _resume_prereqs(json_headers: dict[str, str], job_id: int | None) -> tuple[int, int | None]:
    """PUT portfolio + POST application; returns (failures, app_id)."""
    failures = 0
    status, _, _ = http_request(
        "PUT", "/api/portfolio", headers=json_headers, body=json_body(_PORTFOLIO_BODY)
    )
    failures += _tally(check("PUT /api/portfolio (resume prereq)", status == 200))
    app_status, _, app_body = http_request(
        "POST",
        "/api/applications",
        headers=json_headers,
        body=json_body({"jobId": job_id}),
    )
    app_id = json.loads(app_body).get("id") if app_status == 201 else None
    failures += _tally(check("POST /api/applications (resume prereq)", app_id is not None))
    return failures, app_id


def deploy_config_checks() -> int:
    """Static checks on render.yaml / Dockerfile / removed legacy files."""
    failures = 0
    render = (ROOT / "render.yaml").read_text(encoding="utf-8")
    has_migrate = "preDeployCommand" in render and "alembic upgrade head" in render
    failures += _tally(check("render.yaml has preDeployCommand", has_migrate))
    failures += _tally(
        check("render.yaml marks API_KEY secret (sync: false)", "sync: false" in render)
    )
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    failures += _tally(check("Dockerfile uses locked uv sync", "uv sync --locked" in dockerfile))
    no_flask = "gunicorn" not in dockerfile and "flask" not in dockerfile.lower()
    failures += _tally(check("no Flask/gunicorn leftovers in Dockerfile", no_flask))
    for gone in ("app.py", "requirements.txt", "schema.sql"):
        failures += _tally(check(f"{gone} removed", not (ROOT / gone).exists()))
    return failures


def restore_drill() -> bool:
    """Prove backup/restore works: dump -> wipe schema -> restore -> verify."""
    # /drill.dump lives inside the ephemeral db container, not the host.
    dump = compose_exec(
        "db", "pg_dump", "-U", "postgres", "-Fc", "-f", "/drill.dump", "job_tracker"
    )
    if dump.returncode != 0:
        print(f"  pg_dump failed: {dump.stderr.strip()[:300]}")
        return False
    wipe = compose_exec(
        "db",
        "psql",
        "-U",
        "postgres",
        "-d",
        "job_tracker",
        "-c",
        "DROP SCHEMA public CASCADE; CREATE SCHEMA public;",
    )
    restore = compose_exec(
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
        print(
            f"  wipe/restore failed: {wipe.stderr.strip()[:200]} / "
            f"{restore.stderr.strip()[:200]}"
        )
        return False
    status, _, _ = http_request("GET", "/api/readyz")
    return status == 200


def migration_drift_check() -> bool:
    """Run the Alembic drift check in a throwaway testcontainers Postgres."""
    drift = subprocess.run(
        [sys.executable, "scripts/check_migration_drift.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )
    if drift.returncode == 0:
        print("  PASS alembic drift check")
        return True
    print("  FAIL alembic drift check")
    print((drift.stdout + drift.stderr)[:2000])
    return False


def auth_headers() -> tuple[dict[str, str], dict[str, str]]:
    """Bearer auth + JSON content headers for the pinned smoke key."""
    auth = {"Authorization": f"Bearer {API_KEY}"}
    return auth, {**auth, "Content-Type": "application/json"}

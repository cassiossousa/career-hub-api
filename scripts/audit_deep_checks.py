"""Check blocks for the deep audit: resume lifecycle, deploy config, drills."""

from __future__ import annotations

import json
import subprocess
import sys

from scripts.audit_deep_lib import (
    API_KEY,
    ROOT,
    check,
    compose_exec,
    http_request,
    json_body,
)


def resume_smoke(json_headers: dict[str, str], auth: dict[str, str], job_id: int | None) -> int:
    """Exercise the resume lifecycle: upsert -> read -> submit -> lock."""
    failures = 0
    portfolio_body = json_body(
        {
            "locale": "en",
            "basics": {
                "fullName": "Audit User",
                "headline": "Engineer",
                "subtitle": "Builds things",
                "username": "audit",
                "location": "BR",
            },
        }
    )
    status, _, _ = http_request("PUT", "/api/portfolio", headers=json_headers, body=portfolio_body)
    failures += 0 if check("PUT /api/portfolio (resume prereq)", status == 200) else 1

    app_status, _, app_body = http_request(
        "POST",
        "/api/applications",
        headers=json_headers,
        body=json_body({"jobId": job_id}),
    )
    app_id = json.loads(app_body).get("id") if app_status == 201 else None
    failures += 0 if check("POST /api/applications (resume prereq)", app_id is not None) else 1

    resume_doc = {
        "locale": "en",
        "summary": "Audit resume summary",
        "basics": {
            "fullName": "Audit User",
            "headline": "Engineer",
            "subtitle": "Builds things",
            "username": "audit",
            "location": "BR",
        },
    }
    resume_body = json_body(resume_doc)
    status, _, _ = http_request(
        "PUT",
        f"/api/applications/{app_id}/resume",
        headers=json_headers,
        body=resume_body,
    )
    failures += 0 if check("PUT application resume", status == 200) else 1
    status, _, resume_resp = http_request("GET", f"/api/applications/{app_id}/resume", headers=auth)
    ok = status == 200 and bool(json.loads(resume_resp).get("summary"))
    failures += 0 if check("GET application resume", ok) else 1
    status, _, _ = http_request(
        "PATCH",
        f"/api/applications/{app_id}",
        headers=json_headers,
        body=json_body({"status": "applied"}),
    )
    failures += 0 if check("submit application", status == 200) else 1
    status, _, locked = http_request(
        "PUT",
        f"/api/applications/{app_id}/resume",
        headers=json_headers,
        body=resume_body,
    )
    ok = status == 409 and json.loads(locked).get("error", {}).get("code") == "resume_locked"
    failures += 0 if check("submitted resume locked (409)", ok) else 1
    return failures


def deploy_config_checks() -> int:
    """Static checks on render.yaml / Dockerfile / removed legacy files."""
    failures = 0
    render = (ROOT / "render.yaml").read_text(encoding="utf-8")
    has_migrate = "preDeployCommand" in render and "alembic upgrade head" in render
    failures += 0 if check("render.yaml has preDeployCommand", has_migrate) else 1
    failures += (
        0 if check("render.yaml marks API_KEY secret (sync: false)", "sync: false" in render) else 1
    )
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    failures += (
        0 if check("Dockerfile uses locked uv sync", "uv sync --locked" in dockerfile) else 1
    )
    no_flask = "gunicorn" not in dockerfile and "flask" not in dockerfile.lower()
    failures += 0 if check("no Flask/gunicorn leftovers in Dockerfile", no_flask) else 1
    for gone in ("app.py", "requirements.txt", "schema.sql"):
        failures += 0 if check(f"{gone} removed", not (ROOT / gone).exists()) else 1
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

#!/usr/bin/env python3
"""Deep post-generation audit: Docker/Compose smoke + deploy-config checks.

Requires Docker. Brings the stack up from .env.example, polls health, runs an
authenticated API round-trip, validates render.yaml, then tears down.
Set AUDIT_DEEP_KEEP_UP=1 to leave the compose stack (and its volumes) running.
Check blocks live in ``scripts/audit_deep_checks.py``; primitives in
``scripts/audit_deep_lib.py``.
"""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.audit_deep_checks import (
    auth_headers,
    deploy_config_checks,
    migration_drift_check,
    restore_drill,
    resume_smoke,
)
from scripts.audit_deep_lib import (
    API_KEY,
    check,
    compose,
    http_request,
    json_body,
    teardown,
    wait_for_health,
)


def main() -> int:
    failures = 0

    print("== compose config ==")
    result = compose("config", "-q", check=False)
    failures += (
        0
        if check("docker compose config", result.returncode == 0, result.stderr.strip()[:300])
        else 1
    )

    print("== compose up --build -d ==")
    result = compose("up", "--build", "-d", check=False)
    if not check("compose up", result.returncode == 0, result.stderr.strip()[:300]):
        compose("down", "-v", check=False)
        return 1

    try:
        print("== health poll ==")
        if not check("health endpoint", wait_for_health()):
            failures += 1

        print("== API smoke ==")
        status, _, body = http_request("GET", "/api/health")
        ok = status == 200 and json.loads(body).get("status") == "ok"
        failures += 0 if check("public health", ok) else 1

        status, _, _ = http_request("GET", "/api/readyz")
        failures += 0 if check("readiness endpoint (200)", status == 200) else 1

        status, _, body = http_request(
            "GET", "/api/nope", headers={"Authorization": f"Bearer {API_KEY}"}
        )
        ok = status == 404 and json.loads(body).get("error", {}).get("code") == "not_found"
        failures += 0 if check("unknown route returns 404 envelope", ok) else 1

        auth, json_headers = auth_headers()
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
        failures += 0 if check("authenticated POST /api/jobs", status == 201) else 1
        status, _, _ = http_request("POST", "/api/jobs", headers=json_headers, body=job_body)
        failures += 0 if check("duplicate job returns 409", status == 409) else 1
        status, _, body = http_request("GET", "/api/jobs", headers=auth)
        ok = status == 200 and json.loads(body).get("total", 0) >= 1
        failures += 0 if check("authenticated GET /api/jobs", ok) else 1

        failures += resume_smoke(json_headers, auth, job_id)

        print("== deploy config ==")
        failures += deploy_config_checks()

        print("== restore drill ==")
        # Prove backup/restore actually works: dump -> wipe schema -> restore ->
        # verify via the API. Runs entirely inside the throwaway audit volume.
        failures += (
            0 if check("pg_dump/restore round-trip preserves schema", restore_drill()) else 1
        )

        print("== migration drift ==")
        failures += 0 if check("alembic drift check", migration_drift_check()) else 1
    finally:
        teardown()

    if failures:
        print(f"\naudit_deep FAILED ({failures} check(s))", file=sys.stderr)
        return 1
    print("\naudit_deep PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

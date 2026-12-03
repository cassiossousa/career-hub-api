#!/usr/bin/env python3
"""Deep post-generation audit: Docker/Compose smoke + deploy-config checks.

Requires Docker. Brings the stack up from .env.example, polls health, runs an
authenticated API round-trip, validates render.yaml, then tears down.
Set AUDIT_DEEP_KEEP_UP=1 to leave the compose stack (and its volumes) running.
Check blocks live in ``scripts/audit_deep_checks.py``; primitives in
``scripts/audit_deep_lib.py``.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.audit_deep_checks import (
    api_smoke,
    deploy_config_checks,
    migration_drift_check,
    restore_drill,
)
from scripts.audit_deep_lib import check, compose, teardown, wait_for_health


def _stack_checks() -> int:
    """All in-stack audit checks; assumes compose is already up."""
    failures = 0
    print("== health poll ==")
    if not check("health endpoint", wait_for_health()):
        failures += 1

    print("== API smoke ==")
    failures += api_smoke()

    print("== deploy config ==")
    failures += deploy_config_checks()

    print("== restore drill ==")
    # Prove backup/restore actually works: dump -> wipe schema -> restore ->
    # verify via the API. Runs entirely inside the throwaway audit volume.
    failures += int(not check("pg_dump/restore round-trip preserves schema", restore_drill()))

    print("== migration drift ==")
    failures += int(not check("alembic drift check", migration_drift_check()))
    return failures


def main() -> int:
    failures = 0

    print("== compose config ==")
    result = compose("config", "-q", check=False)
    failures += int(
        not check("docker compose config", result.returncode == 0, result.stderr.strip()[:300])
    )

    print("== compose up --build -d ==")
    result = compose("up", "--build", "-d", check=False)
    if not check("compose up", result.returncode == 0, result.stderr.strip()[:300]):
        compose("down", "-v", check=False)
        return 1

    try:
        failures += _stack_checks()
    finally:
        teardown()

    if failures:
        print(f"\naudit_deep FAILED ({failures} check(s))", file=sys.stderr)
        return 1
    print("\naudit_deep PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

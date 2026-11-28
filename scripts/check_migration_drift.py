#!/usr/bin/env python3
"""Alembic drift gate: fresh container -> upgrade head -> `alembic check`.

Fails when SQLAlchemy models diverge from the migration head (AI edited a model
without generating a revision). Requires Docker. See
.agents/context/0009-toolkit-evidence-matrix.md.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from testcontainers.community.postgres import PostgresContainer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.db_utils import plain_postgres_url

ROOT = Path(__file__).resolve().parents[1]


def _run(cmd: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)


def main() -> int:
    if shutil.which("docker") is None:
        print("Docker is required for the migration drift check.", file=sys.stderr)
        return 2

    with PostgresContainer("postgres:16.16-alpine") as postgres:
        url = plain_postgres_url(postgres.get_connection_url())
        env = os.environ.copy()
        previous = env.get("DATABASE_URL")
        env["DATABASE_URL"] = url
        try:
            upgrade = _run([sys.executable, "-m", "alembic", "upgrade", "head"], env)
            if upgrade.returncode != 0:
                print(upgrade.stdout + upgrade.stderr, file=sys.stderr)
                return upgrade.returncode
            check = _run([sys.executable, "-m", "alembic", "check"], env)
            print(check.stdout + check.stderr)
            if check.returncode != 0:
                print("Migration drift detected: models and alembic head differ.", file=sys.stderr)
                return check.returncode
            print("Migration drift check passed: models match alembic head.")
            return 0
        finally:
            if previous is None:
                env.pop("DATABASE_URL", None)
            else:
                env["DATABASE_URL"] = previous


if __name__ == "__main__":
    raise SystemExit(main())

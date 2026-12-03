#!/usr/bin/env python3
"""CI-only Alembic round-trip gate on a throwaway PostgreSQL container.

Runs ``upgrade head`` (every migration in order), ``downgrade base`` (every
rollback in order), then ``upgrade head`` again. It fails unless the version
stamp, empty base state, schema dump, and ORM drift check all stay consistent.
Requires Docker; intended for CI, not the deterministic local gate.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from testcontainers.community.postgres import PostgresContainer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.db_utils import plain_postgres_url

ROOT = Path(__file__).resolve().parents[1]
POSTGRES_IMAGE = "postgres:16.16-alpine"


def _run(cmd: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)


def _alembic(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return _run([sys.executable, "-m", "alembic", *args], env)


def _print_failure(result: subprocess.CompletedProcess[str], phase: str) -> int:
    print(result.stdout + result.stderr, file=sys.stderr)
    print(f"Migration round-trip failed during {phase}.", file=sys.stderr)
    return result.returncode or 1


def _container_exec(postgres: PostgresContainer, command: list[str]) -> tuple[int | None, bytes]:
    exec_in_container = postgres.exec
    result = exec_in_container(command)
    return result.exit_code, result.output


def _exec_sql(postgres: PostgresContainer, sql: str) -> str:
    exit_code, output = _container_exec(
        postgres, ["psql", "-U", postgres.username, "-d", postgres.dbname, "-Atc", sql]
    )
    if exit_code != 0:
        raise RuntimeError(output.decode("utf-8", errors="replace").strip())
    return output.decode("utf-8", errors="replace").strip()


def _public_relations(postgres: PostgresContainer) -> set[str]:
    output = _exec_sql(
        postgres,
        """
        SELECT c.relname
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'
          AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
          AND c.relname <> 'alembic_version'
        ORDER BY c.relname
        """,
    )
    return {line for line in output.splitlines() if line}


def _version_count(postgres: PostgresContainer) -> int:
    return int(_exec_sql(postgres, "SELECT count(*) FROM alembic_version"))


def _current_revision(postgres: PostgresContainer) -> str:
    return _exec_sql(postgres, "SELECT version_num FROM alembic_version")


def _schema_dump(postgres: PostgresContainer) -> str:
    exit_code, output = _container_exec(
        postgres,
        [
            "pg_dump",
            "-U",
            postgres.username,
            "-d",
            postgres.dbname,
            "--schema-only",
            "--no-owner",
            "--no-privileges",
        ],
    )
    if exit_code != 0:
        raise RuntimeError(output.decode("utf-8", errors="replace").strip())
    lines = output.decode("utf-8", errors="replace").splitlines()
    return "\n".join(line for line in lines if not line.startswith(("\\restrict", "\\unrestrict")))


def _head_revision() -> str:
    heads = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini"))).get_heads()
    if len(heads) != 1:
        raise RuntimeError(f"Expected exactly one Alembic head, found {heads!r}")
    return heads[0]


def _upgrade_and_snapshot(
    postgres: PostgresContainer, env: dict[str, str], head: str, phase: str
) -> str | None:
    result = _alembic(env, "upgrade", "head")
    if result.returncode != 0:
        _print_failure(result, phase)
        return None
    print(result.stdout + result.stderr)
    if _current_revision(postgres) != head:
        print(f"Expected alembic_version {head!r} after {phase}.", file=sys.stderr)
        return None
    return _schema_dump(postgres)


def _rollback_to_base(postgres: PostgresContainer, env: dict[str, str]) -> bool:
    result = _alembic(env, "downgrade", "base")
    if result.returncode != 0:
        _print_failure(result, "downgrade base")
        return False
    print(result.stdout + result.stderr)
    remaining = _public_relations(postgres)
    if remaining:
        print(f"Relations remain after downgrade base: {sorted(remaining)}", file=sys.stderr)
        return False
    if _version_count(postgres) != 0:
        print("alembic_version still has rows after downgrade base.", file=sys.stderr)
        return False
    return True


def _verify_replay(
    postgres: PostgresContainer, env: dict[str, str], head: str, schema_before: str
) -> int:
    """Replay upgrade + drift check; returns process-style exit code."""
    schema_after = _upgrade_and_snapshot(postgres, env, head, "replay upgrade head")
    if schema_after is None:
        return 1
    if schema_after != schema_before:
        print("Schema dump changed after downgrade/replay cycle.", file=sys.stderr)
        return 1

    drift = _alembic(env, "check")
    if drift.returncode != 0:
        return _print_failure(drift, "alembic check")
    print(drift.stdout + drift.stderr)
    return 0


def main() -> int:
    if shutil.which("docker") is None:
        print("Docker is required for the migration round-trip check.", file=sys.stderr)
        return 2

    head = _head_revision()
    with PostgresContainer(POSTGRES_IMAGE) as postgres:
        env = os.environ.copy()
        env["DATABASE_URL"] = plain_postgres_url(postgres.get_connection_url())

        schema_before = _upgrade_and_snapshot(postgres, env, head, "initial upgrade head")
        if schema_before is None or not _rollback_to_base(postgres, env):
            return 1
        if _verify_replay(postgres, env, head, schema_before) != 0:
            return 1

    print("Migration round-trip check passed: upgrade, downgrade, replay, drift.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

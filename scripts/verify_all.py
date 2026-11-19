#!/usr/bin/env python3
"""Deterministic local verification gate. Aborts on the first failure.

Mirrors the CI `verify` job. Run: uv run python scripts/verify_all.py
"""

from __future__ import annotations

import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

# `alembic/` is not a package (no __init__.py — adding one would shadow the
# alembic library), so pylint gets its files enumerated explicitly.
ALEMBIC_FILES = sorted(str(path) for path in Path("alembic").rglob("*.py") if path.is_file())


@dataclass(frozen=True)
class Step:
    name: str
    argv: list[str]


STEPS: list[Step] = [
    Step("ruff lint", ["ruff", "check", "src", "alembic", "tests", "scripts"]),
    Step("black", ["black", "--check", "src", "alembic", "tests", "scripts"]),
    Step("mypy strict", ["mypy", "src", "alembic", "tests", "scripts"]),
    Step("import-linter", ["lint-imports"]),
    Step("architecture AST", [sys.executable, "scripts/check_architecture.py"]),
    Step("case sensitivity", [sys.executable, "scripts/check_case_sensitivity.py"]),
    Step("migration lint", [sys.executable, "scripts/check_migrations.py"]),
    Step("single-migration gate", [sys.executable, "scripts/check_single_migration.py"]),
    Step("dead code (vulture)", [sys.executable, "scripts/check_dead_code.py"]),
    Step("deptry", ["deptry", "src", "alembic", "tests"]),
    # semgrep runs via `uvx` (ephemeral env) instead of a project dependency:
    # its pinned transitive deps (mcp, opentelemetry) carry unfixable CVEs
    # that would otherwise poison the audited lockfile. See ADR 0009.
    Step(
        "semgrep",
        [
            "uvx",
            "--from",
            "semgrep",
            "semgrep",
            "scan",
            "--config",
            ".semgrep.yml",
            "--error",
            "src",
            "scripts",
            "tests",
            "alembic",
        ],
    ),
    # Coverage spans unit+contract+integration in one run: persistence-layer
    # code is exercised by the Docker-backed integration suite, so measuring
    # coverage without it under-reports the real tested surface.
    Step(
        "tests (coverage, all suites)",
        [
            "pytest",
            "tests/unit",
            "tests/contract",
            "tests/integration",
            "--cov=src/job_tracker_api",
            "--cov-branch",
            "--cov-report=term-missing",
            "--cov-fail-under=90",
            "-q",
        ],
    ),
    Step("bandit", ["bandit", "-r", "src", "-ll", "-q"]),
    Step("pip-audit", ["pip-audit"]),
    Step(
        "clone detection",
        ["pylint", "--disable=all", "--enable=duplicate-code", "src", "scripts"],
    ),
    Step(
        "module length",
        [
            "pylint",
            "--disable=all",
            "--enable=too-many-lines",
            "src",
            "tests",
            "scripts",
            *ALEMBIC_FILES,
        ],
    ),
    Step("openapi snapshot", [sys.executable, "scripts/export_openapi.py", "--check"]),
    Step("lockfile check", [sys.executable, "-m", "uv", "lock", "--check"]),
]


def main() -> int:
    total_start = time.monotonic()
    for index, step in enumerate(STEPS, start=1):
        print(f"\n=== [{index}/{len(STEPS)}] {step.name} ===", flush=True)
        start = time.monotonic()
        result = subprocess.run(step.argv)
        elapsed = time.monotonic() - start
        if result.returncode != 0:
            print(f"\nFAILED: {step.name} (exit {result.returncode})", file=sys.stderr)
            return result.returncode
        print(f"--- {step.name} passed in {elapsed:.1f}s")
    print(f"\nverify_all PASSED in {time.monotonic() - total_start:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

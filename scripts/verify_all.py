#!/usr/bin/env python3
"""Deterministic local verification gate. Aborts on the first failure.

Mirrors the CI `verify` job. Run: uv run python scripts/verify_all.py
Pass ``--keep-going`` to run every step and report all failures at once.
Pass ``--parallel`` to schedule independent steps concurrently (bounded
by CPU count); ``depends_on`` keeps artifact producers ahead of consumers.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.verify_steps import RunOptions, Step, run_steps

# `alembic/` is not a package (no __init__.py — adding one would shadow the
# alembic library), so pylint gets its files enumerated explicitly.
ALEMBIC_FILES = sorted(str(path) for path in Path("alembic").rglob("*.py") if path.is_file())

# Design checkers adopted in the catalog-delta-2 pass (ADR 0028):
# signature-consistency and return-path rules that run clean today.
# too-many-arguments/locals/return-statements deferred — current
# FastAPI filter handlers and parser functions exceed pylint's
# defaults; recorded in ADR 0028.
_MODULE_CHECKS = (
    "too-many-lines,arguments-differ,arguments-renamed,"
    "signature-differs,inconsistent-return-statements,unnecessary-pass,"
    "too-many-branches,too-many-statements,too-many-boolean-expressions"
)
# Spec files are exempt from C0302, matching the career-hub max-lines split.
_TEST_MODULE_CHECKS = _MODULE_CHECKS.replace("too-many-lines,", "")

STEPS: list[Step] = [
    Step("ruff lint", ["ruff", "check", "src", "alembic", "tests", "scripts"]),
    Step("black", ["black", "--check", "src", "alembic", "tests", "scripts"]),
    Step("mypy strict", ["mypy", "src", "alembic", "tests", "scripts"]),
    Step("import-linter", ["lint-imports"]),
    Step("architecture AST", [sys.executable, "scripts/check_architecture.py"]),
    Step("case sensitivity", [sys.executable, "scripts/check_case_sensitivity.py"]),
    Step("new-code regression tests", [sys.executable, "scripts/check_new_code_tests.py"]),
    Step("diff-size gate", [sys.executable, "scripts/check_diff_size.py"]),
    Step("or-chain gate", [sys.executable, "scripts/check_or_chains.py"]),
    Step("data-literal gate", [sys.executable, "scripts/check_data_literals.py"]),
    Step("complexity gate", [sys.executable, "scripts/check_complexity.py"]),
    Step("migration lint", [sys.executable, "scripts/check_migrations.py"]),
    Step("single-migration gate", [sys.executable, "scripts/check_single_migration.py"]),
    Step("dead code (vulture)", [sys.executable, "scripts/check_dead_code.py"]),
    Step(
        "lint suppressions",
        [sys.executable, "scripts/check_lint_suppressions.py"],
    ),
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
    # Coverage spans unit+contract+integration+script-gate tests in one run:
    # persistence-layer code is exercised by the Docker-backed integration
    # suite, so measuring coverage without it under-reports the real tested
    # surface; tests/scripts keeps every check_*.py gate falsification-tested.
    Step(
        "tests (coverage, all suites)",
        [
            "pytest",
            # pytest-randomly is installed for the CI `test-shuffle` job; the
            # deterministic gates must keep a fixed order (ADR 0028).
            "-p",
            "no:randomly",
            "tests/unit",
            "tests/contract",
            "tests/integration",
            "tests/scripts",
            "--cov=src/job_tracker_api",
            "--cov-branch",
            "--cov-report=term-missing",
            "--cov-report=json:coverage.json",
            "--cov-fail-under=90",
            "-q",
        ],
        # Distinct COVERAGE_FILE per pytest-cov run: parallel steps share
        # the cwd, and the default `.coverage` data file would interleave.
        env=(("COVERAGE_FILE", ".coverage.all-suites"),),
    ),
    # scripts/ coverage: gate scripts are falsification-tested in-process by
    # tests/scripts; measured separately so the 90% total floor above keeps
    # scoping to src/job_tracker_api. scripts-coverage.json feeds the diff
    # coverage step. No floor — patch coverage is the enforcement.
    Step(
        "scripts coverage",
        [
            "pytest",
            "-p",
            "no:randomly",
            "tests/scripts",
            "--cov=scripts",
            "--cov-branch",
            "--cov-report=json:scripts-coverage.json",
            "--cov-fail-under=0",
            "-q",
        ],
        env=(("COVERAGE_FILE", ".coverage.scripts"),),
    ),
    # Patch coverage: every executable line this diff touches under src/ or
    # scripts/ must be executed by the suites above. Reads coverage.json +
    # scripts-coverage.json; skips when artifacts are absent (e.g. coverage
    # step failed under --keep-going).
    Step(
        "diff coverage",
        [sys.executable, "scripts/check_diff_coverage.py"],
        depends_on=("tests (coverage, all suites)", "scripts coverage"),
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
            f"--enable={_MODULE_CHECKS}",
            "src",
            "scripts",
            *ALEMBIC_FILES,
        ],
    ),
    # C0302 stays off tests/ — spec files are exempt, matching career-hub.
    Step(
        "module checks (tests)",
        [
            "pylint",
            "--disable=all",
            f"--enable={_TEST_MODULE_CHECKS}",
            "tests",
        ],
    ),
    Step("openapi snapshot", [sys.executable, "scripts/export_openapi.py", "--check"]),
    Step("lockfile check", [sys.executable, "-m", "uv", "lock", "--check"]),
]


def main() -> int:
    return run_steps(
        STEPS,
        "verify_all",
        RunOptions(
            keep_going="--keep-going" in sys.argv,
            parallel="--parallel" in sys.argv,
        ),
    )


if __name__ == "__main__":
    raise SystemExit(main())

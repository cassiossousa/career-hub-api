#!/usr/bin/env python3
"""Balanced pre-push gate: static/type/migration/openapi checks plus unit+contract tests.

This is intentionally narrower than ``verify_all.py`` (no coverage-measured
integration suite, semgrep, bandit, pip-audit, pylint clone/module checks).
``verify_all.py`` remains the mandatory Definition-of-Done and CI gate. Steps
are selected from ``verify_pipeline.STEPS`` by name so the shared commands cannot
drift apart.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.verify_pipeline import STEPS
from scripts.verify_steps import RunOptions, Step, run_steps

# Cheapest-first ordering: lint/format, then the fast test slice, then the
# slower static gates. Names must match ``verify_pipeline.STEPS`` exactly.
PRE_PUSH_ORDER = [
    "ruff lint",
    "black",
    "tests (unit+contract, no coverage)",
    "mypy strict",
    "import-linter",
    "architecture AST",
    "case sensitivity",
    "new-code regression tests",
    "diff-size gate",
    "or-chain gate",
    "data-literal gate",
    "complexity gate",
    "migration lint",
    "single-migration gate",
    "single-use gate",
    "dead code (vulture)",
    "deptry",
    "openapi snapshot",
    "lockfile check",
]

# Narrower than verify_all's coverage-measured all-suites pytest run: no
# integration suite (Docker/testcontainers) and no --cov gate, keeping the
# hook fast while still exercising unit + contract behavior.
UNIT_CONTRACT_TESTS = Step(
    "tests (unit+contract, no coverage)",
    [
        "pytest",
        "-p",
        "no:randomly",
        "tests/unit",
        "tests/contract",
        "-q",
    ],
)


def pre_push_steps() -> list[Step]:
    by_name = {step.name: step for step in STEPS}
    by_name[UNIT_CONTRACT_TESTS.name] = UNIT_CONTRACT_TESTS
    return [by_name[name] for name in PRE_PUSH_ORDER]


def main() -> int:
    return run_steps(
        pre_push_steps(),
        "verify_pre_push",
        RunOptions(keep_going="--keep-going" in sys.argv),
    )


if __name__ == "__main__":
    raise SystemExit(main())

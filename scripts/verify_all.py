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

from scripts.verify_pipeline import STEPS
from scripts.verify_steps import RunOptions, run_steps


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

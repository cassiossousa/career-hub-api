#!/usr/bin/env python3
"""Shared step runner for the deterministic verification gates.

``verify_all.py`` (Definition of Done / CI mirror) and ``verify_pre_push.py``
(local hook gate) both compose their own step lists and delegate execution
here so the run/abort/report behavior stays identical.

``--keep-going`` runs every step even after failures and prints a full
per-step report at the end; the default remains fail-fast.
"""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    name: str
    argv: list[str]


Runner = Callable[[list[str]], subprocess.CompletedProcess[bytes] | int]


def _default_runner(argv: list[str]) -> int:
    return subprocess.run(argv).returncode


def run_steps(
    steps: Sequence[Step],
    label: str,
    *,
    keep_going: bool = False,
    runner: Runner | None = None,
) -> int:
    run = runner or _default_runner
    total_start = time.monotonic()
    failures: list[tuple[Step, int]] = []
    completed = 0
    for index, step in enumerate(steps, start=1):
        if failures and not keep_going:
            break
        completed = index
        print(f"\n=== [{index}/{len(steps)}] {step.name} ===", flush=True)
        start = time.monotonic()
        result = run(step.argv)
        code = result if isinstance(result, int) else result.returncode
        elapsed = time.monotonic() - start
        if code != 0:
            failures.append((step, code))
            print(f"FAILED: {step.name} (exit {code})", file=sys.stderr)
            if not keep_going:
                break
        else:
            print(f"--- {step.name} passed in {elapsed:.1f}s")
    if not failures:
        print(f"\n{label} PASSED in {time.monotonic() - total_start:.1f}s")
        return 0
    skipped = len(steps) - completed
    suffix = f" ({skipped} step(s) not run)" if skipped > 0 else ""
    print(
        f"\n{label} FAILED: {len(failures)} step(s) failed{suffix}",
        file=sys.stderr,
    )
    return failures[0][1]

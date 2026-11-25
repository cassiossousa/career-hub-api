#!/usr/bin/env python3
"""Shared step runner for the deterministic verification gates.

``verify_all.py`` (Definition of Done / CI mirror) and ``verify_pre_push.py``
(local hook gate) both compose their own step lists and delegate execution
here so the run/abort/report behavior stays identical.
"""

from __future__ import annotations

import subprocess
import sys
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    name: str
    argv: list[str]


def run_steps(steps: list[Step], label: str) -> int:
    total_start = time.monotonic()
    for index, step in enumerate(steps, start=1):
        print(f"\n=== [{index}/{len(steps)}] {step.name} ===", flush=True)
        start = time.monotonic()
        result = subprocess.run(step.argv)
        elapsed = time.monotonic() - start
        if result.returncode != 0:
            print(f"\nFAILED: {step.name} (exit {result.returncode})", file=sys.stderr)
            return result.returncode
        print(f"--- {step.name} passed in {elapsed:.1f}s")
    print(f"\n{label} PASSED in {time.monotonic() - total_start:.1f}s")
    return 0

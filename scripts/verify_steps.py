#!/usr/bin/env python3
"""Shared step runner for the deterministic verification gates.

``verify_all.py`` (Definition of Done / CI mirror) and ``verify_pre_push.py``
(local hook gate) both compose their own step lists and delegate execution
here so the run/abort/report behavior stays identical.

``--keep-going`` runs every step even after failures and prints a full
per-step report at the end; the default remains fail-fast. ``--parallel``
(verify_all only) schedules independent steps concurrently via
``scripts/verify_plan.py``; ``depends_on`` keeps artifact producers ahead
of consumers. Log lines use the docker-style format from
``scripts/verify_log.py``.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial

from scripts.verify_log import log_line
from scripts.verify_plan import (
    ParallelConfig,
    Step,
    StepResult,
    _log_done,
    _log_start,
    run_parallel,
)

__all__ = ["RunOptions", "Step", "run_steps"]

TAIL_LIMIT = 8000

Runner = Callable[[list[str]], subprocess.CompletedProcess[bytes] | int]


@dataclass(frozen=True)
class RunOptions:
    keep_going: bool = False
    parallel: bool = False
    concurrency: int | None = None
    runner: Runner | None = None


def _stream_process(step: Step) -> StepResult:
    """Run one step, streaming child output raw while keeping an 8KB tail."""
    env = {**os.environ, **dict(step.env)}
    start = time.monotonic()
    proc = subprocess.Popen(
        step.argv,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=0,
    )
    stream = proc.stdout
    if stream is None:
        raise RuntimeError(f"{step.name}: stdout pipe unavailable")
    # Raw byte passthrough — decoding here would mangle child output and
    # crash on consoles that cannot encode it (cp1252 on Windows).
    out = sys.stdout.buffer
    tail = bytearray()
    while chunk := stream.read(4096):
        out.write(chunk)
        out.flush()
        tail += chunk
        if len(tail) > TAIL_LIMIT:
            del tail[:-TAIL_LIMIT]
    return StepResult(
        step=step,
        code=proc.wait(),
        seconds=time.monotonic() - start,
        tail=bytes(tail).decode("utf-8", "replace"),
    )


def _execute(step: Step, runner: Runner | None) -> StepResult:
    if runner is not None:
        start = time.monotonic()
        result = runner(step.argv)
        code = result if isinstance(result, int) else result.returncode
        return StepResult(step, code, time.monotonic() - start, "")
    return _stream_process(step)


def _run_sequential(
    steps: Sequence[Step],
    label: str,
    *,
    keep_going: bool,
    runner: Runner | None,
) -> list[StepResult]:
    results: list[StepResult] = []
    for index, step in enumerate(steps, start=1):
        _log_start(label, index, len(steps), step)
        result = _execute(step, runner)
        results.append(result)
        _log_done(label, result)
        if result.code != 0 and not keep_going:
            break
    return results


def _report_outcome(results: list[StepResult], skipped: int, label: str, elapsed: float) -> int:
    failures = [result for result in results if result.code != 0]
    if not failures:
        log_line("INFO", label, f"{label} PASSED in {elapsed:.1f}s")
        return 0
    suffix = f" ({skipped} step(s) not run)" if skipped > 0 else ""
    log_line(
        "ERROR",
        label,
        f"{label} FAILED: {len(failures)} step(s) failed{suffix}",
    )
    failed_names = ", ".join(result.step.name for result in failures)
    log_line("ERROR", label, f"Failed steps: {failed_names}")
    return failures[0].code


def run_steps(
    steps: Sequence[Step],
    label: str,
    options: RunOptions | None = None,
) -> int:
    opts = options or RunOptions()
    total_start = time.monotonic()
    if opts.parallel:
        config = ParallelConfig(
            keep_going=opts.keep_going,
            concurrency=opts.concurrency,
            execute=partial(_execute, runner=opts.runner),
        )
        results = run_parallel(steps, label, config)
    else:
        results = _run_sequential(steps, label, keep_going=opts.keep_going, runner=opts.runner)
    elapsed = time.monotonic() - total_start
    return _report_outcome(results, len(steps) - len(results), label, elapsed)

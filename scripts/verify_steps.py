#!/usr/bin/env python3
"""Shared step runner for the deterministic verification gates.

``verify_all.py`` (Definition of Done / CI mirror) and ``verify_pre_push.py``
(local hook gate) both compose their own step lists and delegate execution
here so the run/abort/report behavior stays identical.

``--keep-going`` runs every step even after failures and prints a full
per-step report at the end; the default remains fail-fast. ``--parallel``
(verify_all only) schedules independent steps concurrently via
``scripts/verify_plan.py``; ``depends_on`` keeps artifact producers ahead
of consumers. Log lines use the docker-style format below (merged from the
former ``scripts/verify_log.py`` — its only consumer).
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial

__all__ = ["RunOptions", "Step", "run_steps"]

TAIL_LIMIT = 8000

_LEVEL_COLORS = {"INFO": "\x1b[34m", "WARN": "\x1b[33m", "ERROR": "\x1b[31m"}
_RESET = "\x1b[0m"


def _timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _colorize(level: str, text: str) -> str:
    if not sys.stdout.isatty():
        return text
    return f"{_LEVEL_COLORS.get(level, '')}{text}{_RESET}"


def log_line(level: str, component: str, message: str) -> None:
    """Emit one ``[ts] [LEVEL] [component] message`` line."""
    stream = sys.stderr if level == "ERROR" else sys.stdout
    print(
        f"[{_timestamp()}] [{_colorize(level, level.ljust(5))}] [{component}] {message}",
        file=stream,
        flush=True,
    )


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
        log_step_start(label, index, len(steps), step)
        result = _execute(step, runner)
        results.append(result)
        log_step_done(label, result)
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


CONCURRENCY_LIMIT = 8
# Lines of a failed step's captured tail replayed into the log — pylint
# violations sit above its ~10-line rating block, so 15 can hide the cause.
FAILURE_TAIL_LINES = 40


@dataclass(frozen=True)
class Step:
    name: str
    argv: list[str]
    depends_on: tuple[str, ...] = ()
    env: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class StepResult:
    step: Step
    code: int
    seconds: float
    tail: str


@dataclass(frozen=True)
class ParallelConfig:
    keep_going: bool
    concurrency: int | None
    execute: Callable[[Step], StepResult]


def _resolve_concurrency(concurrency: int | None) -> int:
    if concurrency is not None:
        return max(1, min(CONCURRENCY_LIMIT, concurrency))
    return max(1, min(CONCURRENCY_LIMIT, os.cpu_count() or 1))


def _check_names(steps: Sequence[Step]) -> None:
    names = [step.name for step in steps]
    duplicates = {name for name in names if names.count(name) > 1}
    if duplicates:
        raise ValueError(f"duplicate step names: {sorted(duplicates)}")
    known = set(names)
    for step in steps:
        for dep in step.depends_on:
            if dep not in known:
                raise ValueError(f"unknown prerequisite {dep!r} for {step.name!r}")


def _check_acyclic(steps: Sequence[Step]) -> None:
    # Kahn's algorithm: reject prerequisite cycles.
    pending = {step.name: set(step.depends_on) for step in steps}
    while pending:
        ready = [name for name, deps in pending.items() if not deps]
        if not ready:
            raise ValueError("step plan contains a prerequisite cycle")
        for name in ready:
            del pending[name]
        for deps in pending.values():
            deps.difference_update(ready)


def _validate_plan(steps: Sequence[Step]) -> dict[str, int]:
    _check_names(steps)
    _check_acyclic(steps)
    return {step.name: index for index, step in enumerate(steps)}


def _deps_failed(step: Step, results: dict[str, StepResult]) -> list[str] | None:
    """Failed prerequisite names, ``[]`` when ready, ``None`` while waiting."""
    if not all(dep in results for dep in step.depends_on):
        return None
    return [dep for dep in step.depends_on if results[dep].code != 0]


def _blocked_result(step: Step, failed: list[str]) -> StepResult:
    return StepResult(
        step=step,
        code=0,
        seconds=0.0,
        tail=f"not run because prerequisite(s) failed: {', '.join(failed)}",
    )


def log_step_start(label: str, index: int, total: int, step: Step) -> None:
    log_line("INFO", label, f"[{index}/{total}] {step.name}")


def log_step_done(label: str, result: StepResult) -> None:
    if "not run because" in result.tail:
        log_line("INFO", label, f"NOT RUN {result.step.name}")
        log_line("ERROR", label, result.tail.strip())
        return
    if result.code == 0:
        log_line("INFO", label, f"ok   {result.step.name} ({result.seconds:.1f}s)")
        return
    log_line("ERROR", label, f"FAIL {result.step.name} ({result.seconds:.1f}s)")
    tail = "\n".join(result.tail.rstrip().splitlines()[-FAILURE_TAIL_LINES:])
    if tail:
        log_line("ERROR", label, tail)


class _Scheduler:
    """Mutable scheduling state for one parallel run."""

    def __init__(self, steps: Sequence[Step], label: str, config: ParallelConfig) -> None:
        self._steps = list(steps)
        self._label = label
        self._config = config
        self._indexes = _validate_plan(self._steps)
        self._limit = _resolve_concurrency(config.concurrency)
        self._results: dict[str, StepResult] = {}
        self._pending = list(self._steps)
        self._running: dict[Future[StepResult], Step] = {}
        self._stop_launching = False

    def run(self) -> list[StepResult]:
        total = len(self._steps)
        with ThreadPoolExecutor(max_workers=self._limit) as pool:
            while self._pending or self._running:
                self._mark_blocked(total)
                if not self._stop_launching:
                    self._launch_ready(pool, total)
                if not self._running:
                    break
                done, _ = wait(self._running, return_when=FIRST_COMPLETED)
                self._collect_done(done)
        return [self._results[step.name] for step in self._steps if step.name in self._results]

    def _mark_blocked(self, total: int) -> None:
        for step in list(self._pending):
            failed = _deps_failed(step, self._results)
            if failed:
                self._pending.remove(step)
                blocked = _blocked_result(step, failed)
                self._results[step.name] = blocked
                log_step_start(self._label, self._indexes[step.name] + 1, total, step)
                log_step_done(self._label, blocked)

    def _launch_ready(self, pool: ThreadPoolExecutor, total: int) -> None:
        for step in list(self._pending):
            if len(self._running) >= self._limit:
                break
            if _deps_failed(step, self._results) == []:
                self._pending.remove(step)
                log_step_start(self._label, self._indexes[step.name] + 1, total, step)
                self._running[pool.submit(self._config.execute, step)] = step

    def _collect_done(self, done: set[Future[StepResult]]) -> None:
        """Record settled futures; stop launching after a failure."""
        for future in done:
            step = self._running.pop(future)
            result = future.result()
            self._results[step.name] = result
            log_step_done(self._label, result)
            if result.code != 0 and not self._config.keep_going:
                self._stop_launching = True


def run_parallel(steps: Sequence[Step], label: str, config: ParallelConfig) -> list[StepResult]:
    return _Scheduler(steps, label, config).run()

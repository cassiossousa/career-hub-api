#!/usr/bin/env python3
"""Dependency-aware parallel scheduler for the verify gate steps.

Port of career-hub's ``orchestrator/script-plan-scheduler.mjs``: steps
declare ``depends_on`` by name, ready steps launch up to a CPU-bounded
concurrency limit, a failed prerequisite marks its dependents "not run",
and ``keep_going=False`` stops launching new work after the first failure
(in-flight steps still settle).
"""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass

from scripts.verify_log import log_line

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


def _log_start(label: str, index: int, total: int, step: Step) -> None:
    log_line("INFO", label, f"[{index}/{total}] {step.name}")


def _log_done(label: str, result: StepResult) -> None:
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
                _log_start(self._label, self._indexes[step.name] + 1, total, step)
                _log_done(self._label, blocked)

    def _launch_ready(self, pool: ThreadPoolExecutor, total: int) -> None:
        for step in list(self._pending):
            if len(self._running) >= self._limit:
                break
            if _deps_failed(step, self._results) == []:
                self._pending.remove(step)
                _log_start(self._label, self._indexes[step.name] + 1, total, step)
                self._running[pool.submit(self._config.execute, step)] = step

    def _collect_done(self, done: set[Future[StepResult]]) -> None:
        """Record settled futures; stop launching after a failure."""
        for future in done:
            step = self._running.pop(future)
            result = future.result()
            self._results[step.name] = result
            _log_done(self._label, result)
            if result.code != 0 and not self._config.keep_going:
                self._stop_launching = True


def run_parallel(steps: Sequence[Step], label: str, config: ParallelConfig) -> list[StepResult]:
    return _Scheduler(steps, label, config).run()

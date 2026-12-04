"""Behavior tests for the shared verify step runner (keep-going semantics)."""

from __future__ import annotations

import io
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout

from scripts.verify_steps import Step, run_steps


def _steps(count: int) -> list[Step]:
    return [Step(f"step{i}", ["true"]) for i in range(count)]


def _runner(codes: dict[str, int]) -> tuple[Callable[[list[str]], int], list[str]]:
    calls: list[str] = []

    def run(argv: list[str]) -> int:
        # argv encodes the step index via a marker arg appended by the test.
        name = argv[-1]
        calls.append(name)
        return codes.get(name, 0)

    return run, calls


def _run(
    steps: list[Step], codes: dict[str, int], keep_going: bool
) -> tuple[int, list[str], str, str]:
    run, calls = _runner(codes)
    # Rebind step argv so the fake runner can identify each step.
    named = [Step(s.name, [s.name]) for s in steps]
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = run_steps(named, "gate", keep_going=keep_going, runner=run)
    return code, calls, out.getvalue(), err.getvalue()


def test_fail_fast_stops_at_first_failure() -> None:
    code, calls, _, err = _run(_steps(3), {"step1": 3}, keep_going=False)
    assert calls == ["step0", "step1"]
    assert code == 3
    assert "1 step(s) failed (1 step(s) not run)" in err


def test_keep_going_runs_every_step_and_reports_all_failures() -> None:
    code, calls, _, err = _run(_steps(3), {"step1": 2, "step2": 5}, keep_going=True)
    assert calls == ["step0", "step1", "step2"]
    assert code == 2  # first failure's exit code
    assert "2 step(s) failed" in err
    assert "not run" not in err


def test_all_passing_returns_zero() -> None:
    code, calls, out, _ = _run(_steps(2), {}, keep_going=True)
    assert calls == ["step0", "step1"]
    assert code == 0
    assert "gate PASSED" in out

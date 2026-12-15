"""Unit tests for the dependency-aware parallel step scheduler."""

from __future__ import annotations

import pytest

from scripts.verify_plan import (
    ParallelConfig,
    Step,
    StepResult,
    _blocked_result,
    _deps_failed,
    _log_done,
    _resolve_concurrency,
    _validate_plan,
    run_parallel,
)


def _ok(step: Step) -> StepResult:
    return StepResult(step=step, code=0, seconds=0.01, tail="")


def test_resolve_concurrency_is_bounded() -> None:
    assert _resolve_concurrency(0) == 1
    assert _resolve_concurrency(3) == 3
    assert _resolve_concurrency(999) == 8
    resolved = _resolve_concurrency(None)
    assert 1 <= resolved <= 8


def test_validate_plan_rejects_duplicate_names() -> None:
    steps = [Step("a", ["true"]), Step("a", ["true"])]
    with pytest.raises(ValueError, match="duplicate"):
        _validate_plan(steps)


def test_validate_plan_rejects_unknown_prerequisite() -> None:
    steps = [Step("a", ["true"], depends_on=("ghost",))]
    with pytest.raises(ValueError, match="unknown prerequisite"):
        _validate_plan(steps)


def test_validate_plan_rejects_cycle() -> None:
    steps = [
        Step("a", ["true"], depends_on=("b",)),
        Step("b", ["true"], depends_on=("a",)),
    ]
    with pytest.raises(ValueError, match="cycle"):
        _validate_plan(steps)


def test_deps_failed_states() -> None:
    dep = Step("dep", ["true"])
    child = Step("child", ["true"], depends_on=("dep",))
    waiting = _deps_failed(child, {})
    assert waiting is None
    ready = _deps_failed(child, {"dep": _ok(dep)})
    assert ready == []
    failed_dep = StepResult(step=dep, code=1, seconds=0.0, tail="")
    assert _deps_failed(child, {"dep": failed_dep}) == ["dep"]


def test_blocked_result_marks_not_run() -> None:
    step = Step("child", ["true"], depends_on=("bad",))
    result = _blocked_result(step, ["bad"])
    assert result.code == 0
    assert "not run because prerequisite(s) failed: bad" in result.tail


def test_run_parallel_executes_all_ready_steps() -> None:
    steps = [Step(f"s{i}", ["true"]) for i in range(3)]
    config = ParallelConfig(keep_going=True, concurrency=2, execute=_ok)
    results = run_parallel(steps, "gate", config)
    assert [r.step.name for r in results] == ["s0", "s1", "s2"]
    assert all(r.code == 0 for r in results)


def test_log_done_failure_tail_keeps_early_violation_lines(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Pylint prints violations above its ~10-line rating block; the failure
    # replay must reach past the old 15-line window to keep the cause visible.
    step = Step("module length", ["pylint"])
    lines = [f"src/mod.py:{i}:0: C0302: too many lines" for i in range(1, 31)]
    lines.append("Your code has been rated at 4.50/10")
    result = StepResult(step=step, code=1, seconds=0.1, tail="\n".join(lines))
    _log_done("verify", result)
    err = capsys.readouterr().err
    assert "src/mod.py:1:0: C0302" in err
    assert "src/mod.py:30:0: C0302" in err

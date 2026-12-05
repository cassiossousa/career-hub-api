"""Behavior tests for the shared verify step runner (keep-going semantics)."""

from __future__ import annotations

import io
import subprocess
import sys
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout

import pytest

from scripts.verify_steps import RunOptions, Step, _stream_process, run_steps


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
        code = run_steps(named, "gate", RunOptions(keep_going=keep_going, runner=run))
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


def test_logs_use_docker_style_format() -> None:
    _, _, out, _ = _run(_steps(1), {}, keep_going=False)
    assert "[INFO ] [gate] [1/1] step0" in out
    assert "ok   step0" in out


def _parallel_run(
    steps: list[Step],
    codes: dict[str, int],
    *,
    keep_going: bool = True,
    concurrency: int | None = None,
) -> tuple[int, list[str]]:
    calls: list[str] = []

    def run(argv: list[str]) -> int:
        calls.append(argv[0])
        return codes.get(argv[0], 0)

    code = run_steps(
        steps,
        "gate",
        RunOptions(keep_going=keep_going, parallel=True, concurrency=concurrency, runner=run),
    )
    return code, calls


def test_parallel_respects_dependencies() -> None:
    steps = [
        Step("dep", ["dep"]),
        Step("child", ["child"], depends_on=("dep",)),
        Step("free", ["free"]),
    ]
    code, calls = _parallel_run(steps, {})
    assert code == 0
    assert calls.index("child") > calls.index("dep")
    assert set(calls) == {"dep", "child", "free"}


def test_parallel_failed_prerequisite_skips_dependent() -> None:
    steps = [
        Step("bad", ["bad"]),
        Step("child", ["child"], depends_on=("bad",)),
        Step("free", ["free"]),
    ]
    code, calls = _parallel_run(steps, {"bad": 1}, keep_going=True)
    assert code == 1
    assert "child" not in calls
    assert "free" in calls


def test_parallel_fail_fast_stops_launching_with_concurrency_one() -> None:
    steps = [Step(f"s{i}", [f"s{i}"]) for i in range(3)]
    code, calls = _parallel_run(steps, {"s0": 7}, keep_going=False, concurrency=1)
    assert code == 7
    assert calls == ["s0"]


def test_real_subprocess_streams_merged_output(capsys: pytest.CaptureFixture[str]) -> None:
    step = Step(
        "real",
        [
            sys.executable,
            "-c",
            "import sys;print('out-line');print('err-line',file=sys.stderr)",
        ],
    )
    result = _stream_process(step)
    captured = capsys.readouterr()
    assert result.code == 0
    assert "out-line" in captured.out
    assert "err-line" in captured.out  # stderr is merged into the stream
    assert "out-line" in result.tail


def test_real_subprocess_failure_reports_nonzero(capsys: pytest.CaptureFixture[str]) -> None:
    step = Step(
        "bad-real",
        [sys.executable, "-c", "import sys;print('boom');sys.exit(3)"],
    )
    code = run_steps([step], "gate")
    captured = capsys.readouterr()
    assert code == 3
    assert "boom" in captured.out
    assert "FAIL bad-real" in captured.err


def test_stream_process_trims_tail_beyond_limit() -> None:
    step = Step(
        "noisy",
        [sys.executable, "-c", "print('x' * 9000)"],
    )
    result = _stream_process(step)
    assert result.code == 0
    assert len(result.tail) <= 8000


def test_stream_process_rejects_missing_stdout(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeProc:
        stdout = None

        def wait(self) -> int:
            return 0

    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: FakeProc())
    with pytest.raises(RuntimeError, match="stdout pipe unavailable"):
        _stream_process(Step("x", ["true"]))

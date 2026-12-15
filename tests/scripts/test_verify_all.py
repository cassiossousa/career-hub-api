"""Wiring tests: verify_all runs the shared pipeline step list (ADR 0043)."""

from __future__ import annotations

import sys

import pytest

from scripts import verify_all, verify_pipeline
from scripts.verify_steps import RunOptions, Step


def _step_names() -> list[str]:
    return [step.name for step in verify_pipeline.STEPS]


def test_new_code_regression_step_present() -> None:
    assert "new-code regression tests" in _step_names()


def test_step_runs_gate_script() -> None:
    step = next(s for s in verify_pipeline.STEPS if s.name == "new-code regression tests")
    assert step.argv[-1] == "scripts/check_new_code_tests.py"


def test_step_directly_after_case_sensitivity() -> None:
    names = _step_names()
    assert names.index("new-code regression tests") == names.index("case sensitivity") + 1


def test_diff_size_gate_step_present() -> None:
    assert "diff-size gate" in _step_names()


def test_diff_size_gate_runs_gate_script() -> None:
    step = next(s for s in verify_pipeline.STEPS if s.name == "diff-size gate")
    assert step.argv[-1] == "scripts/check_diff_size.py"


def test_diff_size_gate_directly_after_new_code_regression() -> None:
    names = _step_names()
    assert names.index("diff-size gate") == names.index("new-code regression tests") + 1


def _run_main(monkeypatch: pytest.MonkeyPatch, argv: list[str]) -> RunOptions:
    seen: dict[str, object] = {}

    def fake_run_steps(steps: list[Step], label: str, options: RunOptions | None = None) -> int:
        seen["steps"] = steps
        seen["label"] = label
        seen["options"] = options
        return 0

    monkeypatch.setattr(sys, "argv", ["verify_all.py", *argv])
    monkeypatch.setattr(verify_all, "run_steps", fake_run_steps)
    assert verify_all.main() == 0
    assert seen["steps"] is verify_pipeline.STEPS
    assert seen["label"] == "verify_all"
    options = seen["options"]
    assert isinstance(options, RunOptions)
    return options


def test_main_runs_pipeline_with_label(monkeypatch: pytest.MonkeyPatch) -> None:
    options = _run_main(monkeypatch, [])
    assert options.keep_going is False
    assert options.parallel is False


def test_main_forwards_keep_going_and_parallel(monkeypatch: pytest.MonkeyPatch) -> None:
    options = _run_main(monkeypatch, ["--keep-going", "--parallel"])
    assert options.keep_going is True
    assert options.parallel is True

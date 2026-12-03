"""Wiring test: the new-code regression gate is a verify_all step (ADR 0043)."""

from __future__ import annotations

from scripts import verify_all


def _step_names() -> list[str]:
    return [step.name for step in verify_all.STEPS]


def test_new_code_regression_step_present() -> None:
    assert "new-code regression tests" in _step_names()


def test_step_runs_gate_script() -> None:
    step = next(s for s in verify_all.STEPS if s.name == "new-code regression tests")
    assert step.argv[-1] == "scripts/check_new_code_tests.py"


def test_step_directly_after_case_sensitivity() -> None:
    names = _step_names()
    assert names.index("new-code regression tests") == names.index("case sensitivity") + 1

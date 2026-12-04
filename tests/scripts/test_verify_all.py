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


def test_diff_coverage_step_present() -> None:
    assert "diff coverage" in _step_names()


def test_diff_coverage_step_runs_gate_script() -> None:
    step = next(s for s in verify_all.STEPS if s.name == "diff coverage")
    assert step.argv[-1] == "scripts/check_diff_coverage.py"


def test_diff_coverage_step_directly_after_scripts_coverage() -> None:
    names = _step_names()
    coverage = "scripts coverage"
    assert names.index("diff coverage") == names.index(coverage) + 1


def test_scripts_coverage_step_runs_script_suite() -> None:
    step = next(s for s in verify_all.STEPS if s.name == "scripts coverage")
    assert "tests/scripts" in step.argv
    assert "--cov=scripts" in step.argv

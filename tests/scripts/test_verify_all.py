"""Wiring test: the new-code regression gate is a verify_all step (ADR 0043)."""

from __future__ import annotations

import sys

import pytest

from scripts import verify_all
from scripts.verify_steps import RunOptions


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


def test_diff_size_gate_step_present() -> None:
    assert "diff-size gate" in _step_names()


def test_diff_size_gate_runs_gate_script() -> None:
    step = next(s for s in verify_all.STEPS if s.name == "diff-size gate")
    assert step.argv[-1] == "scripts/check_diff_size.py"


def test_diff_size_gate_directly_after_new_code_regression() -> None:
    names = _step_names()
    assert names.index("diff-size gate") == names.index("new-code regression tests") + 1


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


def test_diff_coverage_depends_on_both_coverage_steps() -> None:
    step = next(s for s in verify_all.STEPS if s.name == "diff coverage")
    assert set(step.depends_on) == {
        "tests (coverage, all suites)",
        "scripts coverage",
    }


def test_parallel_coverage_steps_use_distinct_data_files() -> None:
    all_suites = next(s for s in verify_all.STEPS if s.name == "tests (coverage, all suites)")
    scripts_cov = next(s for s in verify_all.STEPS if s.name == "scripts coverage")
    env_all = dict(all_suites.env)
    env_scripts = dict(scripts_cov.env)
    assert env_all["COVERAGE_FILE"] != env_scripts["COVERAGE_FILE"]
    assert env_all["COVERAGE_FILE"].startswith(".coverage")
    assert env_scripts["COVERAGE_FILE"].startswith(".coverage")


def test_main_forwards_keep_going_and_parallel_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[object] = []

    def fake_run_steps(*args: object, **kwargs: object) -> int:
        captured.extend(args)
        return 0

    monkeypatch.setattr(verify_all, "run_steps", fake_run_steps)
    monkeypatch.setattr(sys, "argv", ["verify_all.py", "--keep-going", "--parallel"])
    assert verify_all.main() == 0
    options = captured[2]
    assert isinstance(options, RunOptions)
    assert options.keep_going is True
    assert options.parallel is True

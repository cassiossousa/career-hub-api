"""Wiring tests for scripts/verify_pipeline.py — the shared step list."""

from __future__ import annotations

from scripts import verify_pipeline
from scripts.verify_pipeline import _MODULE_CHECKS, _TEST_MODULE_CHECKS
from scripts.verify_pre_push import PRE_PUSH_ORDER


def test_step_names_are_unique() -> None:
    names = [step.name for step in verify_pipeline.STEPS]
    assert len(names) == len(set(names))


def test_every_step_has_a_command() -> None:
    for step in verify_pipeline.STEPS:
        assert step.argv, f"{step.name}: empty argv"
        assert all(isinstance(arg, str) and arg for arg in step.argv)


def test_pre_push_order_names_all_resolve() -> None:
    from scripts.verify_pre_push import UNIT_CONTRACT_TESTS

    by_name = {step.name for step in verify_pipeline.STEPS}
    # The unit+contract step is injected locally by verify_pre_push, not a
    # pipeline step — every other name must resolve.
    missing = [
        name for name in PRE_PUSH_ORDER if name != UNIT_CONTRACT_TESTS.name and name not in by_name
    ]
    assert missing == []


def test_pre_push_order_has_no_duplicates() -> None:
    assert len(PRE_PUSH_ORDER) == len(set(PRE_PUSH_ORDER))


def test_single_use_gate_follows_single_migration_gate() -> None:
    names = [step.name for step in verify_pipeline.STEPS]
    assert "single-use gate" in names
    assert names.index("single-use gate") == names.index("single-migration gate") + 1
    step = verify_pipeline.STEPS[names.index("single-use gate")]
    assert step.argv[-1] == "scripts/check_single_use.py"


def test_module_checks_exempt_tests_from_line_cap() -> None:
    assert "too-many-lines" in _MODULE_CHECKS
    assert "too-many-lines" not in _TEST_MODULE_CHECKS
    # Every other design checker runs on both src/scripts/alembic and tests/.
    shared = set(_MODULE_CHECKS.split(",")) - {"too-many-lines"}
    assert shared <= set(_TEST_MODULE_CHECKS.split(","))


def test_alembic_files_are_enumerated() -> None:
    # alembic/ is not a package, so pylint gets explicit file args.
    assert verify_pipeline.ALEMBIC_FILES
    assert all(path.endswith(".py") for path in verify_pipeline.ALEMBIC_FILES)

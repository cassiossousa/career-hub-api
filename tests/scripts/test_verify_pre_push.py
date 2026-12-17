"""Wiring test: the new-code regression gate runs in verify_pre_push (ADR 0043)."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import pytest

from scripts import verify_pre_push

if TYPE_CHECKING:
    from scripts.verify_steps import RunOptions, Step


def test_pre_push_order_includes_gate() -> None:
    order = verify_pre_push.PRE_PUSH_ORDER
    assert "new-code regression tests" in order
    assert order.index("new-code regression tests") == order.index("case sensitivity") + 1


def test_pre_push_order_includes_diff_size_gate() -> None:
    order = verify_pre_push.PRE_PUSH_ORDER
    assert "diff-size gate" in order
    assert order.index("diff-size gate") == order.index("new-code regression tests") + 1


def test_pre_push_order_includes_single_use_gate() -> None:
    order = verify_pre_push.PRE_PUSH_ORDER
    assert "single-use gate" in order
    assert order.index("single-use gate") == order.index("single-migration gate") + 1


def test_pre_push_steps_resolve_gate() -> None:
    names = [step.name for step in verify_pre_push.pre_push_steps()]
    assert "new-code regression tests" in names
    assert "diff-size gate" in names
    assert "single-use gate" in names


def test_main_forwards_keep_going_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, RunOptions | None] = {}

    def fake_run_steps(steps: list[Step], label: str, options: RunOptions | None = None) -> int:
        captured["options"] = options
        return 0

    monkeypatch.setattr(verify_pre_push, "run_steps", fake_run_steps)
    monkeypatch.setattr(sys, "argv", ["verify_pre_push.py", "--keep-going"])

    assert verify_pre_push.main() == 0
    options = captured["options"]
    assert options is not None
    assert options.keep_going is True


def test_pre_push_steps_follow_declared_order() -> None:
    from scripts import verify_pipeline

    steps = verify_pre_push.pre_push_steps()
    assert [step.name for step in steps] == verify_pre_push.PRE_PUSH_ORDER
    # Every name except the locally-injected unit+contract step must resolve
    # to a real pipeline step.
    pipeline_names = {step.name for step in verify_pipeline.STEPS}
    local_only = {verify_pre_push.UNIT_CONTRACT_TESTS.name}
    assert set(verify_pre_push.PRE_PUSH_ORDER) - local_only <= pipeline_names

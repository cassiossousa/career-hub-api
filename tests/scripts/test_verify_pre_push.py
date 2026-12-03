"""Wiring test: the new-code regression gate runs in verify_pre_push (ADR 0043)."""

from __future__ import annotations

from scripts import verify_pre_push


def test_pre_push_order_includes_gate() -> None:
    order = verify_pre_push.PRE_PUSH_ORDER
    assert "new-code regression tests" in order
    assert order.index("new-code regression tests") == order.index("case sensitivity") + 1


def test_pre_push_steps_resolve_gate() -> None:
    names = [step.name for step in verify_pre_push.pre_push_steps()]
    assert "new-code regression tests" in names

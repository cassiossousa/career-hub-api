"""Shared patch-application helpers for in-memory fake repositories."""

from __future__ import annotations


def pick[T](new: T | None, current: T) -> T:
    """Return the patch value when set, otherwise keep the current value."""
    return current if new is None else new


def pick_clear[T](new: T | None, current: T | None, *, clear: bool) -> T | None:
    """``clear`` wins; otherwise a set patch value replaces the current one."""
    if clear:
        return None
    return current if new is None else new

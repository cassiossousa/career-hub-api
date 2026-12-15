"""Specs for the single_use package barrel."""

from __future__ import annotations

import scripts.single_use as pkg


def test_barrel_exposes_public_api() -> None:
    assert callable(pkg.build_modules)
    assert callable(pkg.evaluate)
    assert set(pkg.__all__) == {"build_modules", "evaluate"}

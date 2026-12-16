"""Specs for the Module record shared by the single-use gate."""

from __future__ import annotations

from scripts.single_use.model import Module


def test_module_defaults_are_empty_collections() -> None:
    m = Module(rel="a.py", dotted="a", is_init=False, is_test=False, target=True)
    assert m.defs == set()
    assert m.from_imports == []
    assert m.plain_imports == []
    assert m.attr_paths == []
    assert m.used_names == set()
    assert m.provides == {}
    assert m.star_sources == []
    assert m.consumers == set()
    assert m.def_kinds == {}


def test_module_accepts_explicit_surface() -> None:
    m = Module(
        rel="b.py",
        dotted="b",
        is_init=True,
        is_test=False,
        target=True,
        defs={"f"},
        def_kinds={"f": "func"},
        used_names={"f"},
    )
    assert m.defs == {"f"}
    assert m.def_kinds == {"f": "func"}
    assert m.is_init is True

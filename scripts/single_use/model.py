"""Shared types for the single-use gate's import graph."""

from __future__ import annotations

from dataclasses import dataclass, field

_FromImport = tuple[int, str | None, list[tuple[str, str | None]], bool]
_Imp = tuple[str, str | None]


@dataclass
class Module:
    """One scanned .py file plus its lazily resolved import surface."""

    rel: str
    dotted: str
    is_init: bool
    is_test: bool
    target: bool
    defs: set[str] = field(default_factory=set)
    from_imports: list[_FromImport] = field(default_factory=list)
    plain_imports: list[_Imp] = field(default_factory=list)
    attr_paths: list[str] = field(default_factory=list)
    used_names: set[str] = field(default_factory=set)
    provides: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    star_sources: list[str] = field(default_factory=list)
    consumers: set[str] = field(default_factory=set)
    def_kinds: dict[str, str] = field(default_factory=dict)

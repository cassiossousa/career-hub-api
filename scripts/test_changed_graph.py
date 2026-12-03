#!/usr/bin/env python3
"""Import-graph helpers for ``scripts/test_changed.py``.

Builds the ``job_tracker_api`` module dependency graph with stdlib ``ast``
so change selection can follow transitive imports without importing the
package under test.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = ROOT / "src" / "job_tracker_api"
PKG = "job_tracker_api"
SRC_PREFIX = f"src/{PKG}/"


def module_name_for(rel_path: str) -> str | None:
    """src/job_tracker_api/a/b.py -> job_tracker_api.a.b (None outside src)."""
    if not rel_path.startswith(SRC_PREFIX) or not rel_path.endswith(".py"):
        return None
    parts = list(Path(rel_path).with_suffix("").parts)[2:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join([PKG, *parts]) if parts else PKG


def _resolve_from(module: str, level: int, is_init: bool) -> str:
    """Resolve a relative-import base to an absolute module prefix."""
    parts = module.split(".")
    # For a regular module a.b.c the package is a.b; for __init__ (a.b) it is a.b.
    package = parts if is_init else parts[:-1]
    up = level - 1
    if up > len(package):
        return ""
    return ".".join(package[: len(package) - up]) if up else ".".join(package)


def _absolute_bases(node: ast.ImportFrom) -> list[str]:
    if node.module is None:
        return []
    if node.module == PKG or node.module.startswith(PKG + "."):
        return [node.module]
    return []


def _from_bases(node: ast.ImportFrom, module_name: str, is_init: bool) -> list[str]:
    """Absolute module prefixes an ImportFrom can reach."""
    if not node.level:
        return _absolute_bases(node)
    pkg_base = _resolve_from(module_name, node.level, is_init)
    if not pkg_base:
        return []
    # `from ..domain import jobs` -> package + ".domain".
    return [f"{pkg_base}.{node.module}" if node.module else pkg_base]


def _import_names(node: ast.Import) -> list[str]:
    return [a.name for a in node.names if a.name == PKG or a.name.startswith(PKG + ".")]


def _record_from_import(
    node: ast.ImportFrom, found: set[str], module_name: str, is_init: bool
) -> None:
    for base in _from_bases(node, module_name, is_init):
        found.add(base)
        # `from pkg import submodule` — the alias may name a submodule.
        found.update(f"{base}.{a.name}" for a in node.names)


def imports_of(path: Path, module_name: str) -> set[str]:
    """job_tracker_api modules reachable via this file's import statements."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    is_init = path.name == "__init__.py"
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(_import_names(node))
        elif isinstance(node, ast.ImportFrom):
            _record_from_import(node, found, module_name, is_init)
    return found


def build_src_graph() -> dict[str, set[str]]:
    """module name -> job_tracker_api modules it imports (src only)."""
    graph: dict[str, set[str]] = {}
    for path in sorted(SRC_ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        name = module_name_for(rel)
        if name is None:
            continue
        graph[name] = imports_of(path, name)
    return graph


def test_files(dirs: tuple[str, ...]) -> list[Path]:
    files: list[Path] = []
    for d in dirs:
        root = ROOT / d
        if root.is_dir():
            files.extend(sorted(root.rglob("test_*.py")))
    return files


def _closure_hits(modules: set[str], graph: dict[str, set[str]], test_path: Path, rel: str) -> bool:
    """True when the test's transitive job_tracker_api imports hit ``modules``."""
    pending = list(imports_of(test_path, rel))
    seen: set[str] = set()
    while pending:
        mod = pending.pop()
        if mod in modules:
            return True
        if mod in seen:
            continue
        seen.add(mod)
        deps = graph.get(mod)
        if deps:
            pending.extend(deps)
    return False


def related_specs(modules: set[str], dirs: tuple[str, ...]) -> set[str]:
    """Test files whose transitive import closure hits a changed module."""
    graph = build_src_graph()
    selected: set[str] = set()
    for test_path in test_files(dirs):
        rel = test_path.relative_to(ROOT).as_posix()
        if _closure_hits(modules, graph, test_path, rel):
            selected.add(rel)
    return selected

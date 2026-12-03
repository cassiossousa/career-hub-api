#!/usr/bin/env python3
"""Pure classification/mapping rules for ``check_new_code_tests.py`` (ADR 0043).

No git, no I/O beyond reading candidate files, no CLI — every function here is
unit-testable in isolation. See ``check_new_code_tests.py`` for the gate
semantics this implements.
"""

from __future__ import annotations

import ast
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
SRC_PREFIX = "src/job_tracker_api/"
SCRIPTS_PREFIX = "scripts/"
TESTS_PREFIX = "tests/"
EXEMPT_PREFIXES = ("tests/", "alembic/", "docs/", ".agents/", ".github/")
EXEMPT_NAMES = {"openapi.json", "uv.lock", "pyproject.toml", ".semgrep.yml", ".gitignore"}
SHORT_STEM_MAX = 3


def _is_exempt_path(rel: str) -> bool:
    """Paths that can never be gate targets."""
    name = PurePosixPath(rel).name
    if not rel.endswith(".py") or name in EXEMPT_NAMES or rel.endswith(".md"):
        return True
    return rel.startswith(EXEMPT_PREFIXES) or not rel.startswith((SCRIPTS_PREFIX, SRC_PREFIX))


def _is_all_assign(stmt: ast.stmt) -> bool:
    """``__all__ = ...`` assignment (single Name target)."""
    if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
        return False
    target = stmt.targets[0]
    return isinstance(target, ast.Name) and target.id == "__all__"


def _is_barrel_stmt(stmt: ast.stmt) -> bool:
    """Import/from-import statement, or an ``__all__`` assignment."""
    return isinstance(stmt, (ast.Import, ast.ImportFrom)) or _is_all_assign(stmt)


def _is_non_barrel_init(path: Path) -> bool:
    """src ``__init__.py`` needs coverage unless it is a pure re-export barrel.

    Barrel = docstring + imports + ``__all__`` only (no defs/classes/other
    statements). Unreadable or unparseable files fail safe -> treated as
    non-barrel (coverage required).
    """
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return True
    body = tree.body[1:] if ast.get_docstring(tree) is not None else tree.body
    return not all(_is_barrel_stmt(s) for s in body)


def is_target(rel: str, *, root: Path = ROOT) -> bool:
    """True when a changed path is production code that needs test coverage."""
    if _is_exempt_path(rel):
        return False
    if rel.startswith(SCRIPTS_PREFIX):
        return True
    if not rel.startswith(SRC_PREFIX):
        return False
    if PurePosixPath(rel).name != "__init__.py":
        return True
    return _is_non_barrel_init(root / rel)


def src_test_tokens(rel: str) -> set[str]:
    """Filename stems a ``tests/**/test_*.py`` file may contain to cover ``rel``.

    ``__init__`` stems and stems of <=3 chars also accept the parent directory
    name as an alternate token.
    """
    path = PurePosixPath(rel)
    tokens = {path.stem}
    if (path.stem == "__init__" or len(path.stem) <= SHORT_STEM_MAX) and path.parent.name:
        tokens.add(path.parent.name)
    return tokens


def _is_test_file_rel(rel: str) -> bool:
    name = PurePosixPath(rel).name
    return rel.startswith(TESTS_PREFIX) and name.startswith("test_") and rel.endswith(".py")


def mapped_test_candidates(target: str, changed: set[str]) -> list[str]:
    """Changed test files that map to ``target`` (before the assertion check)."""
    if target.startswith(SCRIPTS_PREFIX):
        expected = f"{TESTS_PREFIX}scripts/test_{PurePosixPath(target).stem}.py"
        return [expected] if expected in changed else []
    tokens = src_test_tokens(target)
    matched = [
        rel
        for rel in changed
        if _is_test_file_rel(rel) and any(token in PurePosixPath(rel).stem for token in tokens)
    ]
    return sorted(matched)


# Receiver names that make ``raises``/``fail`` a real assertion call.
_ASSERTION_OWNERS: dict[str, frozenset[str]] = {
    "raises": frozenset({"pytest"}),
    "fail": frozenset({"pytest", "self"}),
}


def _is_assertion_call(node: ast.AST) -> bool:
    """pytest.raises/pytest.fail/self.fail call (with-item context included)."""
    func = node.func if isinstance(node, ast.Call) else None
    if not isinstance(func, ast.Attribute) or func.attr not in _ASSERTION_OWNERS:
        return False
    value = func.value
    name = value.id if isinstance(value, ast.Name) else ""
    return name in _ASSERTION_OWNERS[func.attr]


def test_file_has_real_assertions(path: Path) -> bool:
    """True when the file defines a ``test_*`` function containing a real check.

    A real check is an ``ast.Assert`` or a ``pytest.raises``/``pytest.fail``/
    ``self.fail`` call inside the function body — ``pass`` stubs and asserts
    living only in non-test helpers do not count.
    """
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, ValueError):
        return False
    return any(
        isinstance(inner, ast.Assert) or _is_assertion_call(inner)
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test_")
        for inner in ast.walk(node)
    )


def allowlist_covers(entry_path: str, target: str) -> bool:
    """Exact path match, or prefix match when the entry ends with ``/``."""
    return target == entry_path or (entry_path.endswith("/") and target.startswith(entry_path))

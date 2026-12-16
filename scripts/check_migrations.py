#!/usr/bin/env python3
"""AST lint for Alembic revisions: block zero-downtime killers.

Flags, per migration file (strong_migrations-style):
- ``op.add_column`` with ``nullable=False`` and no ``server_default``
- ``op.drop_column`` / ``op.drop_table``
- ``op.alter_column`` that changes the column type
- ``op.create_index`` without ``postgresql_concurrently=True``
- ``op.execute`` raw SQL

Justified cases: add ``# migration-lint: allow <reason>`` on the call line or
the comment line directly above it.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSIONS = ROOT / "alembic" / "versions"
ALLOW_MARKER = "migration-lint: allow"

DANGEROUS_CALLS = {"drop_column", "drop_table", "execute"}
OP_CALL_ATTRS = {
    "add_column",
    "drop_column",
    "drop_table",
    "alter_column",
    "create_index",
    "execute",
}

violations: list[str] = []


def _is_op_value(value: ast.expr) -> bool:
    return (isinstance(value, ast.Name) and value.id == "op") or (
        isinstance(value, ast.Attribute) and value.attr == "op"
    )


def _is_op_call(node: ast.AST) -> tuple[str, ast.Call] | None:
    if not isinstance(node, ast.Call):
        return None
    func = node.func
    if not (isinstance(func, ast.Attribute) and func.attr in OP_CALL_ATTRS):
        return None
    if _is_op_value(func.value):
        return func.attr, node
    return None


def _has_allow_marker(path: Path, lineno: int) -> bool:
    lines = path.read_text(encoding="utf-8").splitlines()
    for offset in (0, -1, -2):
        idx = lineno - 1 + offset
        if 0 <= idx < len(lines) and ALLOW_MARKER in lines[idx]:
            return True
    return False


def _kwarg(call: ast.Call, name: str) -> ast.expr | None:
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def _is_true(node: ast.expr | None) -> bool:
    return isinstance(node, ast.Constant) and node.value is True


def _is_false(node: ast.expr | None) -> bool:
    return isinstance(node, ast.Constant) and node.value is False


def _check_add_column(rel: Path, lineno: int, call: ast.Call) -> None:
    nullable = _kwarg(call, "nullable")
    server_default = _kwarg(call, "server_default")
    if _is_false(nullable) and server_default is None:
        violations.append(
            f"{rel}:{lineno}: add_column nullable=False without server_default "
            f"requires {ALLOW_MARKER} justification"
        )


def _check_alter_column(rel: Path, lineno: int, call: ast.Call) -> None:
    if _kwarg(call, "type_") is not None or _kwarg(call, "type") is not None:
        violations.append(
            f"{rel}:{lineno}: alter_column type change requires {ALLOW_MARKER} justification"
        )


def _check_create_index(rel: Path, lineno: int, call: ast.Call) -> None:
    if not _is_true(_kwarg(call, "postgresql_concurrently")):
        violations.append(
            f"{rel}:{lineno}: create_index without postgresql_concurrently=True "
            f"requires {ALLOW_MARKER} justification"
        )


def check_call(path: Path, name: str, call: ast.Call) -> None:
    rel = path.relative_to(ROOT)
    lineno = call.lineno

    if name in DANGEROUS_CALLS:
        violations.append(f"{rel}:{lineno}: op.{name} requires {ALLOW_MARKER} justification")
    elif name == "add_column":
        _check_add_column(rel, lineno, call)
    elif name == "alter_column":
        _check_alter_column(rel, lineno, call)
    elif name == "create_index":
        _check_create_index(rel, lineno, call)


def check_file(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        found = _is_op_call(node)
        if found is None:
            continue
        name, call = found
        if _has_allow_marker(path, call.lineno):
            continue
        check_call(path, name, call)


def main() -> int:
    files = sorted(VERSIONS.glob("*.py"))
    for path in files:
        if path.name.startswith("_"):
            continue
        check_file(path)
    if violations:
        print("Migration lint violations:")
        for violation in violations:
            print(f"  - {violation}")
        return 1
    print(f"Migration lint passed ({len(files)} revision files).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

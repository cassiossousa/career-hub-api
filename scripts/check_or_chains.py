#!/usr/bin/env python3
"""Gate: no NEW long boolean ``or`` chains may be added.

Scans ``src/``, ``scripts/``, ``tests/`` and ``alembic/`` for ``ast.BoolOp``
nodes with an ``Or`` operator and more than 5 operands — the shape that hid
the 30-term ``full_name`` guard in ``apply_answer_slots`` before it moved to
the declarative ``apply_slot_rules.json`` contract. Each operand chain is
counted independently: two separate 3-operand ``or`` groups in one statement
are fine; ``and`` chains and ``or`` groups nested inside ``and`` operands are
measured per ``BoolOp`` node. Files that fail ``ast.parse`` are skipped —
syntax is owned by other gates.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import TypeGuard

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.check_gate_lib import cli_paths, iter_python_files

SCAN_DIRS = ("src", "scripts", "tests", "alembic")
MAX_OR_OPERANDS = 5

# Gate tooling contains the pattern strings by necessity.
SELF_EXCLUDE = {
    "scripts/check_or_chains.py",
    "tests/scripts/test_check_or_chains.py",
}


def _is_oversized_or(node: ast.AST) -> TypeGuard[ast.BoolOp]:
    return (
        isinstance(node, ast.BoolOp)
        and isinstance(node.op, ast.Or)
        and len(node.values) > MAX_OR_OPERANDS
    )


def _file_violations(rel: str, path: Path) -> list[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
    except (SyntaxError, UnicodeDecodeError, ValueError):
        # Unparseable files are other gates' problem, not ours.
        return []
    return [
        f"{rel}:{node.lineno} ({len(node.values)} operands)"
        for node in ast.walk(tree)
        if _is_oversized_or(node)
    ]


def find_violations(root: Path) -> list[str]:
    """Return ``relpath:lineno (N operands)`` for every oversized or-chain."""
    violations: list[str] = []
    for rel, path in iter_python_files(root, SCAN_DIRS, SELF_EXCLUDE):
        violations.extend(_file_violations(rel, path))
    return violations


def check(root: Path) -> int:
    violations = find_violations(root)
    if violations:
        print(
            f"Boolean 'or' chains longer than {MAX_OR_OPERANDS} operands "
            "detected — move the table to data or split the condition:",
            file=sys.stderr,
        )
        for line in violations:
            print(f"  {line}", file=sys.stderr)
        return 1
    print("check_or_chains: no oversized boolean 'or' chains found")
    return 0


def main() -> int:
    root, _baseline = cli_paths()
    return check(root)


if __name__ == "__main__":
    raise SystemExit(main())

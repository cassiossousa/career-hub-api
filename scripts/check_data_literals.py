#!/usr/bin/env python3
"""Gate: no NEW large module-level data literals may be added.

Scans ONLY ``src/`` for module-level ``ast.Assign``/``ast.AnnAssign`` whose
value is a ``Tuple``/``List``/``Set``/``Dict`` literal with more than 15
elements — the shape that hid lookup tables (slot patterns, lexicons,
schema enums) inside code where they cannot be reviewed as data. Tables
belong in dedicated data modules or JSON contracts (see
``apply_slot_rules.json``). Counts are compared per file against the
checked-in baseline ``scripts/data_literals_baseline.txt``
(``relpath=count``): any count above baseline — or a literal in a file
absent from it — fails. Counts below baseline are reported so the baseline
can be shrunk; removing literals is always encouraged, never required.

Only ``src/`` is scanned: ``tests/`` legitimately carries fixture tables
and ``scripts/``/``alembic/`` are tooling/migrations, not shipped runtime
data. Files that fail ``ast.parse`` are skipped — syntax is owned by other
gates.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.check_gate_lib import (
    baseline_main,
    iter_baseline_lines,
    iter_python_files,
)

SCAN_DIRS = ("src",)
MAX_LITERAL_ELEMENTS = 15
BASELINE_PATH = Path(__file__).with_name("data_literals_baseline.txt")

# Gate tooling contains the pattern strings by necessity.
SELF_EXCLUDE = {
    "scripts/check_data_literals.py",
    "tests/scripts/test_check_data_literals.py",
}

_LITERAL_TYPES = (ast.Tuple, ast.List, ast.Set, ast.Dict)


def _literal_size(node: ast.expr) -> int:
    if isinstance(node, ast.Dict):
        return len(node.keys)
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return len(node.elts)
    return 0


def _module_literal_count(tree: ast.Module) -> int:
    """Count oversized collection literals assigned at module top level."""
    count = 0
    for node in tree.body:
        value: ast.expr | None = None
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            value = node.value
        if value is None or not isinstance(value, _LITERAL_TYPES):
            continue
        if _literal_size(value) > MAX_LITERAL_ELEMENTS:
            count += 1
    return count


def find_violations(root: Path) -> dict[str, int]:
    """Return ``{relpath: offending-literal count}`` over scanned files."""
    counts: dict[str, int] = {}
    for rel, path in iter_python_files(root, SCAN_DIRS, SELF_EXCLUDE):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        except (SyntaxError, UnicodeDecodeError, ValueError):
            # Unparseable files are other gates' problem, not ours.
            continue
        count = _module_literal_count(tree)
        if count:
            counts[rel] = count
    return counts


def load_baseline(path: Path) -> dict[str, int]:
    baseline: dict[str, int] = {}
    for line in iter_baseline_lines(path):
        rel, _, count_part = line.rpartition("=")
        try:
            baseline[rel.strip()] = int(count_part)
        except ValueError:
            continue
    return baseline


def _added_lines(found: dict[str, int], baseline: dict[str, int]) -> list[str]:
    added: list[str] = []
    for rel, count in sorted(found.items()):
        allowed = baseline.get(rel, 0)
        if count > allowed:
            added.append(f"  {rel}: {count} found, {allowed} baselined")
    return added


def _reduced_lines(found: dict[str, int], baseline: dict[str, int]) -> list[str]:
    return [
        f"  {rel}: {found.get(rel, 0)} found, {allowed} baselined"
        for rel, allowed in sorted(baseline.items())
        if found.get(rel, 0) < allowed
    ]


def check(root: Path, baseline_path: Path) -> int:
    found = find_violations(root)
    baseline = load_baseline(baseline_path)

    added = _added_lines(found, baseline)
    if added:
        print(
            "New oversized module-level data literals detected — "
            "move the table to a data module or JSON contract:",
            file=sys.stderr,
        )
        for line in added:
            print(line, file=sys.stderr)
        return 1

    reduced = _reduced_lines(found, baseline)
    if reduced:
        print("Data literals removed — shrink the baseline:")
        for line in reduced:
            print(line)
    total = sum(found.values())
    print(f"check_data_literals: {total} baselined literal(s), none added")
    return 0


def main() -> int:
    return baseline_main(check, BASELINE_PATH)


if __name__ == "__main__":
    raise SystemExit(main())

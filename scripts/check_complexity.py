#!/usr/bin/env python3
"""Gate: no NEW over-complex functions may be added.

Python-side counterpart of the career-hub ESLint complexity pack
(``complexity`` 6, ``sonarjs/cognitive-complexity`` 8, ``max-depth`` 3,
``max-params`` 4, ``max-lines-per-function`` 45 — see career-hub
``eslint.config.ts`` and ``scripts/complexity_metrics.py`` for the metric
definitions). Counts are compared per file per metric against
``scripts/complexity_baseline.txt`` (``relpath metric=count``): any count
above baseline — or a violation in a file/metric absent from it — fails.
Counts below baseline are reported so the baseline can be shrunk;
refactoring is encouraged, never required.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.check_gate_lib import (
    BaselineDiffMessages,
    baseline_main,
    cli_paths,
    iter_baseline_lines,
    iter_python_files,
    report_baseline_diff,
)

# alembic/ is excluded: applied migration history is never refactored
# (same precedent as the pylint too-many-lines disables on data migrations).
SCAN_DIRS = ("src", "scripts", "tests")
BASELINE_PATH = Path(__file__).with_name("complexity_baseline.txt")

# Gate tooling contains the pattern strings by necessity.
SELF_EXCLUDE = {
    "scripts/check_complexity.py",
    "tests/scripts/test_check_complexity.py",
}


def _file_counts(path: Path, rel: str) -> dict[str, int]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=rel)
    lines = source.splitlines()
    elifs = elif_nodes(tree)
    counts = dict.fromkeys(LIMITS, 0)
    for func in function_nodes(tree):
        metrics = metrics_for(func, lines, elifs)
        for metric, value in metrics.items():
            if value > LIMITS[metric]:
                counts[metric] += 1
    return counts


def _safe_file_counts(rel: str, path: Path) -> dict[str, int] | None:
    try:
        return _file_counts(path, rel)
    except (SyntaxError, UnicodeDecodeError, ValueError):
        # Unparseable files are other gates' problem, not ours.
        return None


def find_violations(root: Path) -> dict[str, dict[str, int]]:
    """Return ``{relpath: {metric: offending-function count}}``."""
    found: dict[str, dict[str, int]] = {}
    for rel, path in iter_python_files(root, SCAN_DIRS, SELF_EXCLUDE):
        counts = _safe_file_counts(rel, path)
        if counts is not None and any(counts.values()):
            found[rel] = counts
    return found


def _added_lines(
    found: dict[str, dict[str, int]], baseline: dict[tuple[str, str], int]
) -> list[str]:
    added: list[str] = []
    for rel, metrics in sorted(found.items()):
        for metric, count in sorted(metrics.items()):
            allowed = baseline.get((rel, metric), 0)
            if count > allowed:
                added.append(f"  {rel} {metric}: {count} found, {allowed} baselined")
    return added


def _reduced_lines(
    found: dict[str, dict[str, int]], baseline: dict[tuple[str, str], int]
) -> list[str]:
    return [
        f"  {rel} {metric}: {found.get(rel, {}).get(metric, 0)} found, {allowed} baselined"
        for (rel, metric), allowed in sorted(baseline.items())
        if found.get(rel, {}).get(metric, 0) < allowed
    ]


def check(root: Path, baseline_path: Path) -> int:
    found = find_violations(root)
    baseline = load_baseline(baseline_path)

    total = sum(sum(metrics.values()) for metrics in found.values())
    return report_baseline_diff(
        _added_lines(found, baseline),
        _reduced_lines(found, baseline),
        BaselineDiffMessages(
            added=(
                "New over-complex functions detected — split the function or "
                "reduce nesting before adding more:"
            ),
            reduced="Complexity reduced — shrink the baseline:",
            summary=f"check_complexity: {total} baselined violation(s), none added",
        ),
    )


def check_strict(root: Path, baseline_path: Path) -> int:
    """Fail on ANY violation — used by CI once the baseline is burned down."""
    found = find_violations(root)
    if not found:
        print("check_complexity: no violations")
        return 0
    print("Over-complex functions detected:", file=sys.stderr)
    for rel, metrics in sorted(found.items()):
        for metric, count in sorted(metrics.items()):
            if count:
                print(f"  {rel} {metric}: {count}", file=sys.stderr)
    return 1


def load_baseline(path: Path) -> dict[tuple[str, str], int]:
    baseline: dict[tuple[str, str], int] = {}
    for line in iter_baseline_lines(path):
        head, _, count_part = line.rpartition("=")
        rel, _, metric = head.rpartition(" ")
        try:
            baseline[(rel.strip(), metric.strip())] = int(count_part)
        except ValueError:
            continue
    return baseline


def main() -> int:
    if "--strict" in sys.argv:
        root, _ = cli_paths(BASELINE_PATH)
        return check_strict(root, BASELINE_PATH)
    return baseline_main(check, BASELINE_PATH)


LIMITS = {
    "cyclomatic": 6,
    "cognitive": 8,
    "depth": 3,
    "length": 45,
    "params": 4,
}

_SCOPE_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
_BLOCK_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
    ast.Match,
    ast.With,
    ast.AsyncWith,
)


def elif_nodes(tree: ast.AST) -> set[int]:
    """Ids of ``If`` nodes that are the sole statement of a parent's orelse."""
    elifs: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and len(node.orelse) == 1:
            only = node.orelse[0]
            if isinstance(only, ast.If):
                elifs.add(id(only))
    return elifs


class _ScopeVisitor(ast.NodeVisitor):
    """Visitor that does not descend into nested scopes."""

    def _skip_scope(self, node: ast.AST) -> None:
        return

    visit_FunctionDef = _skip_scope
    visit_AsyncFunctionDef = _skip_scope
    visit_ClassDef = _skip_scope
    visit_Lambda = _skip_scope


class _Cyclomatic(_ScopeVisitor):
    def __init__(self) -> None:
        self.score = 1

    def _branch(self, node: ast.AST) -> None:
        self.score += 1
        self.generic_visit(node)

    visit_If = _branch
    visit_For = _branch
    visit_AsyncFor = _branch
    visit_While = _branch
    visit_ExceptHandler = _branch
    visit_IfExp = _branch
    visit_Match = _branch

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        self.score += len(node.values) - 1
        self.generic_visit(node)

    def visit_comprehension(self, node: ast.comprehension) -> None:
        self.score += len(node.ifs)
        self.generic_visit(node)


class _Cognitive(_ScopeVisitor):
    """SonarSource-style cognitive complexity over one function scope."""

    def __init__(self, name: str, elifs: set[int]) -> None:
        self.score = 0
        self._name = name
        self._elifs = elifs
        self._nesting = 0

    def _stmts(self, statements: list[ast.stmt]) -> None:
        for stmt in statements:
            self.visit(stmt)

    def _at_nesting(self, statements: list[ast.stmt]) -> None:
        self._nesting += 1
        self._stmts(statements)
        self._nesting -= 1

    def _exprs(self, node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if not isinstance(child, ast.stmt):
                self.visit(child)

    def visit_If(self, node: ast.If) -> None:
        is_elif = id(node) in self._elifs
        self.score += 1 + (0 if is_elif else self._nesting)
        self.visit(node.test)
        self._at_nesting(node.body)
        if not node.orelse:
            return
        if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
            # elif chain: the nested If adds its own hybrid +1.
            self.visit(node.orelse[0])
        else:
            self.score += 1  # plain else: hybrid increment
            self._at_nesting(node.orelse)

    def _loop(self, node: ast.For | ast.AsyncFor | ast.While) -> None:
        self.score += 1 + self._nesting
        self._exprs(node)
        self._at_nesting(node.body)
        self._at_nesting(node.orelse)

    visit_For = _loop
    visit_AsyncFor = _loop
    visit_While = _loop

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        self.score += 1 + self._nesting
        if node.type is not None:
            self.visit(node.type)
        self._at_nesting(node.body)

    def visit_Match(self, node: ast.Match) -> None:
        self.score += 1 + self._nesting
        self.visit(node.subject)
        for case in node.cases:
            self.visit(case)

    def visit_match_case(self, node: ast.match_case) -> None:
        if node.guard is not None:
            self.visit(node.guard)
        self._at_nesting(node.body)

    def visit_IfExp(self, node: ast.IfExp) -> None:
        self.score += 1
        self.generic_visit(node)

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        self.score += 1
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if (isinstance(func, ast.Name) and func.id == self._name) or (
            isinstance(func, ast.Attribute) and func.attr == self._name
        ):
            self.score += 1
        self.generic_visit(node)


def function_nodes(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    return [
        node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]


def _param_count(func: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    args = func.args
    positional = list(args.posonlyargs) + list(args.args)
    if positional and positional[0].arg in {"self", "cls"}:
        positional = positional[1:]
    return (
        len(positional)
        + len(args.kwonlyargs)
        + (1 if args.vararg else 0)
        + (1 if args.kwarg else 0)
    )


def _code_line_count(func: ast.FunctionDef | ast.AsyncFunctionDef, lines: list[str]) -> int:
    first = func.lineno - 1
    last = func.end_lineno or func.lineno
    return sum(
        1
        for i in range(first, last)
        if i < len(lines) and lines[i].strip() and not lines[i].strip().startswith("#")
    )


def _max_depth(node: ast.AST, level: int, elifs: set[int]) -> int:
    if isinstance(node, _BLOCK_NODES) and not (isinstance(node, ast.If) and id(node) in elifs):
        level += 1
    best = level
    for child in ast.iter_child_nodes(node):
        if isinstance(child, _SCOPE_NODES):
            continue
        best = max(best, _max_depth(child, level, elifs))
    return best


def metrics_for(
    func: ast.FunctionDef | ast.AsyncFunctionDef,
    lines: list[str],
    elifs: set[int],
) -> dict[str, int]:
    """Return the five metric values for one function definition."""
    cyclo = _Cyclomatic()
    cog = _Cognitive(func.name, elifs)
    max_depth = 0
    for stmt in func.body:
        cyclo.visit(stmt)
        cog.visit(stmt)
        max_depth = max(max_depth, _max_depth(stmt, 0, elifs))
    return {
        "cyclomatic": cyclo.score,
        "cognitive": cog.score,
        "depth": max_depth,
        "length": _code_line_count(func, lines),
        "params": _param_count(func),
    }


if __name__ == "__main__":
    raise SystemExit(main())

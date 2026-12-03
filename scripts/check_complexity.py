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
    baseline_main,
    cli_paths,
    iter_baseline_lines,
    iter_python_files,
)
from scripts.complexity_metrics import LIMITS, elif_nodes, function_nodes, metrics_for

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

    added = _added_lines(found, baseline)
    if added:
        print(
            "New over-complex functions detected — split the function or "
            "reduce nesting before adding more:",
            file=sys.stderr,
        )
        for line in added:
            print(line, file=sys.stderr)
        return 1

    reduced = _reduced_lines(found, baseline)
    if reduced:
        print("Complexity reduced — shrink the baseline:")
        for line in reduced:
            print(line)
    total = sum(sum(metrics.values()) for metrics in found.values())
    print(f"check_complexity: {total} baselined violation(s), none added")
    return 0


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


if __name__ == "__main__":
    raise SystemExit(main())

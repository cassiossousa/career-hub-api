#!/usr/bin/env python3
"""Diff-coverage (patch coverage) gate.

Every executable line this change adds or modifies under
``src/job_tracker_api/`` or ``scripts/`` must be covered by the test
suite. Coverage data comes from two artifacts emitted by verify_all:
``coverage.json`` (``--cov=src/job_tracker_api`` across all suites) and
``scripts-coverage.json`` (``--cov=scripts`` over tests/scripts — script
gates are falsification-tested in-process, while the 90% total floor
must keep measuring src/ only). A missing artifact skips with exit 0
(the coverage step reports its own failure, and ``--keep-going`` must
not double-fail).

Changed lines = ``git diff -U0 <merge-base>`` against the working tree
(committed + uncommitted tracked changes in one pass, matching the tree the
coverage run measured) plus untracked ``.py`` files (every line counts).
A violation is a changed line that coverage reports in ``missing_lines``;
``excluded_lines`` (``pragma: no cover``, ``if TYPE_CHECKING:``,
``raise NotImplementedError``) and non-executable lines never count.
Branch-partial misses are not line-level data in the json report and are
out of scope for v1.

``--min-patch-coverage`` (default 100) sets the floor as a percentage of
changed executable lines that must be covered.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import check_gate_lib as gate_lib

ROOT = Path(__file__).resolve().parents[1]
COVERED_PREFIXES = ("src/job_tracker_api/", "scripts/")
DEFAULT_COVERAGE = ROOT / "coverage.json"
DEFAULT_SCRIPTS_COVERAGE = ROOT / "scripts-coverage.json"

_git = gate_lib.git
merge_base = gate_lib.merge_base


@dataclass(frozen=True)
class FileCoverage:
    executed: frozenset[int]
    missing: frozenset[int]


def _hunk_new_lines(header: str) -> range:
    """New-side line range of a ``@@ -a,b +c,d @@`` hunk header."""
    parts = header.split("+")
    if len(parts) < 2:
        return range(0)
    plus = parts[1].split(" ")[0]
    start_raw, _, count_raw = plus.partition(",")
    try:
        start, count = int(start_raw), int(count_raw or "1")
    except ValueError:
        return range(0)
    return range(start, start + count)


def parse_diff_lines(diff_text: str) -> dict[str, set[int]]:
    """``git diff -U0`` output -> {repo-relative path: {new-side line numbers}}."""
    changed: dict[str, set[int]] = {}
    current: str | None = None
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            target = line[4:].strip()
            current = None if target == "/dev/null" else target.removeprefix("b/")
            continue
        if line.startswith("@@") and current is not None:
            changed.setdefault(current, set()).update(_hunk_new_lines(line))
    return changed


def untracked_py_files() -> list[str]:
    out = _git("ls-files", "--others", "--exclude-standard")
    return sorted(p for p in gate_lib.split_paths(out) if p.endswith(".py"))


def changed_line_map(base: str, root: Path = ROOT) -> dict[str, set[int]]:
    """Changed executable-candidate lines per file vs the merge-base."""
    changed = parse_diff_lines(_git("diff", "-U0", base))
    for rel in untracked_py_files():
        path = root / rel
        if path.is_file():
            line_count = len(path.read_text(encoding="utf-8").splitlines())
            changed[rel] = set(range(1, line_count + 1))
    return {rel: lines for rel, lines in changed.items() if rel.startswith(COVERED_PREFIXES)}


def load_coverage(path: Path) -> dict[str, FileCoverage]:
    """coverage.py json report -> {path: FileCoverage}; keys are repo-relative."""
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    files = raw.get("files", raw)
    coverage: dict[str, FileCoverage] = {}
    for name, data in files.items():
        # coverage.py emits OS separators; changed paths are posix.
        key = name.replace("\\", "/").lstrip("./")
        coverage[key] = FileCoverage(
            executed=frozenset(data.get("executed_lines", [])),
            missing=frozenset(data.get("missing_lines", [])),
        )
    return coverage


@dataclass(frozen=True)
class PatchResult:
    covered: int
    total: int
    uncovered: dict[str, list[int]]


def evaluate(changed: dict[str, set[int]], coverage: dict[str, FileCoverage]) -> PatchResult:
    """Intersect changed lines with coverage missing/executed line sets."""
    covered = total = 0
    uncovered: dict[str, list[int]] = {}
    for rel in sorted(changed):
        cov = coverage.get(rel)
        if cov is None:
            continue
        executable = cov.executed | cov.missing
        hits = changed[rel] & executable
        misses = sorted(changed[rel] & cov.missing)
        covered += len(hits) - len(misses)
        total += len(hits)
        if misses:
            uncovered[rel] = misses
    return PatchResult(covered=covered, total=total, uncovered=uncovered)


def _report(result: PatchResult, min_pct: float) -> int:
    if result.total == 0:
        print("Diff coverage: no executable changed lines under src/ or scripts/.")
        return 0
    pct = 100.0 * result.covered / result.total
    print(
        f"Diff coverage: {result.covered}/{result.total} changed executable "
        f"lines covered ({pct:.1f}%, floor {min_pct:.0f}%)"
    )
    for rel, lines in result.uncovered.items():
        shown = ", ".join(str(line) for line in lines[:20])
        more = f" (+{len(lines) - 20} more)" if len(lines) > 20 else ""
        print(f"  uncovered {rel}:{shown}{more}")
    if pct < min_pct:
        print(
            f"FAIL: patch coverage {pct:.1f}% below floor "
            f"{min_pct:.0f}%. Cover the changed lines or justify them."
        )
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="base ref (default: merge-base vs origin/main)")
    parser.add_argument("--coverage", default=str(DEFAULT_COVERAGE))
    parser.add_argument("--scripts-coverage", default=str(DEFAULT_SCRIPTS_COVERAGE))
    parser.add_argument("--min-patch-coverage", type=float, default=100.0)
    args = parser.parse_args(argv)

    base = args.base or merge_base()
    if base is None:
        print("No base ref found; diff-coverage check skipped.")
        return 0

    coverage = load_coverage(Path(args.coverage))
    coverage.update(load_coverage(Path(args.scripts_coverage)))
    if not coverage:
        print(
            f"No coverage data at {args.coverage}; run the coverage suite first. "
            "Skipping diff-coverage check."
        )
        return 0

    try:
        changed = changed_line_map(base)
    except subprocess.CalledProcessError as exc:
        print(f"FAIL: git diff against {base!r} failed: {exc}")
        return 1

    return _report(evaluate(changed, coverage), args.min_patch_coverage)


if __name__ == "__main__":
    raise SystemExit(main())

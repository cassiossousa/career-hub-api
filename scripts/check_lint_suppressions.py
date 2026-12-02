#!/usr/bin/env python3
"""Gate: no NEW linter/type suppressions may be added.

Scans ``src/``, ``scripts/``, ``tests/`` and ``alembic/`` for Python comment
suppressions (``# noqa``, ``# type: ignore``, ``# pylint: disable``,
``# pragma: no cover``, ``# fmt: off/on``) using ``tokenize`` so string
literals never false-positive. Counts are compared against the checked-in
baseline ``scripts/lint_suppressions_baseline.txt`` (``path|kind=count``):
any count above baseline — or a suppression in a file/kind absent from it —
fails. Counts below baseline are reported so the baseline can be shrunk;
removing suppressions is always encouraged, never required to pass.
"""

from __future__ import annotations

import io
import sys
import tokenize
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCAN_DIRS = ("src", "scripts", "tests", "alembic")
BASELINE_PATH = Path(__file__).with_name("lint_suppressions_baseline.txt")

# Gate tooling contains the pattern strings by necessity.
SELF_EXCLUDE = {
    "scripts/check_lint_suppressions.py",
    "tests/scripts/test_check_lint_suppressions.py",
}

SUPPRESSION_KINDS = ("noqa", "type-ignore", "pylint-disable", "no-cover", "fmt-off")

_KIND_MARKERS = {
    "noqa": "noqa",
    "type-ignore": "type: ignore",
    "pylint-disable": "pylint: disable",
    "no-cover": "pragma: no cover",
    "fmt-off": "fmt: off",
}


def _comment_kinds(comment: str) -> set[str]:
    text = comment.lstrip("#").strip().lower()
    return {kind for kind, marker in _KIND_MARKERS.items() if marker in text}


def find_suppressions(root: Path) -> Counter[tuple[str, str]]:
    """Return {(relpath, kind): count} over every scanned .py file."""
    counts: Counter[tuple[str, str]] = Counter()
    for scan_dir in SCAN_DIRS:
        base = root / scan_dir
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.py")):
            rel = path.relative_to(root).as_posix()
            if rel in SELF_EXCLUDE:
                continue
            try:
                tokens = tokenize.generate_tokens(
                    io.StringIO(path.read_text(encoding="utf-8")).readline
                )
                for token in tokens:
                    if token.type != tokenize.COMMENT:
                        continue
                    for kind in _comment_kinds(token.string):
                        counts[(rel, kind)] += 1
            except (tokenize.TokenError, SyntaxError, UnicodeDecodeError):
                # Unparseable files are other gates' problem, not ours.
                continue
    return counts


def load_baseline(path: Path) -> dict[tuple[str, str], int]:
    baseline: dict[tuple[str, str], int] = {}
    if not path.is_file():
        return baseline
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        file_part, _, count_part = line.rpartition("=")
        file_kinds, _, kind = file_part.rpartition("|")
        try:
            baseline[(file_kinds, kind)] = int(count_part)
        except ValueError:
            continue
    return baseline


def check(root: Path, baseline_path: Path) -> int:
    found = find_suppressions(root)
    baseline = load_baseline(baseline_path)

    added: list[str] = []
    for (rel, kind), count in sorted(found.items()):
        allowed = baseline.get((rel, kind), 0)
        if count > allowed:
            added.append(f"  {rel} [{kind}]: {count} found, {allowed} baselined")

    reduced = [
        f"  {rel} [{kind}]: {found.get((rel, kind), 0)} found, {allowed} baselined"
        for (rel, kind), allowed in sorted(baseline.items())
        if found.get((rel, kind), 0) < allowed
    ]

    if added:
        print("New lint/type suppressions detected — fix the code instead:", file=sys.stderr)
        for line in added:
            print(line, file=sys.stderr)
        return 1

    if reduced:
        print("Suppressions removed — shrink the baseline:")
        for line in reduced:
            print(line)
    print(f"check_lint_suppressions: {sum(found.values())} baselined suppression(s), none added")
    return 0


def main() -> int:
    root = Path(sys.argv[sys.argv.index("--root") + 1]) if "--root" in sys.argv else REPO_ROOT
    baseline = (
        Path(sys.argv[sys.argv.index("--baseline") + 1])
        if "--baseline" in sys.argv
        else BASELINE_PATH
    )
    return check(root, baseline)


if __name__ == "__main__":
    raise SystemExit(main())

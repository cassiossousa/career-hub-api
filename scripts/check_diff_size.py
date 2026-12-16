#!/usr/bin/env python3
"""Blast-radius gate: count files changed between the merge-base of HEAD and
a base ref (default ``origin/main``) and the committed HEAD tree.

Working-tree and staged-but-uncommitted files are NOT counted - the same
contract as the other verify gates. Exits 1 only when the count exceeds
``--fail`` AND no commit in the range carries the escape marker (default
``large-change``, matching the ``no-visual-change`` commit-marker precedent).
Counts above ``--fail`` with the marker, or above ``--warn`` without it,
warn but pass. A missing base ref or merge-base prints a skip notice and
exits 0 - fresh clones without ``origin/main`` are needs-env, never a fake
failure.

Mirrors career-hub's ``scripts/check-diff-size.mjs``; keep semantics
identical.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

DEFAULT_BASE = "origin/main"
DEFAULT_WARN = 40
DEFAULT_FAIL = 120
DEFAULT_MARKER = "large-change"


def run_git(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)


def merge_base(cwd: Path, base: str) -> str | None:
    """Merge-base sha of ``base`` and HEAD, or None when unresolvable."""
    proc = run_git("merge-base", base, "HEAD", cwd=cwd)
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def changed_files(cwd: Path, base_sha: str) -> list[str]:
    proc = run_git("diff", "--name-only", base_sha, "HEAD", cwd=cwd)
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def range_has_marker(cwd: Path, base_sha: str, marker: str) -> bool:
    proc = run_git("log", "--format=%B", f"{base_sha}..HEAD", cwd=cwd)
    return proc.returncode == 0 and marker in proc.stdout


def evaluate(count: int, warn: int, fail: int, marker_present: bool) -> str:
    """Return 'fail' | 'warn' | 'ok' for a measured diff size."""
    if count > fail and not marker_present:
        return "fail"
    if count > warn:
        return "warn"
    return "ok"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default=DEFAULT_BASE)
    parser.add_argument("--warn", type=int, default=DEFAULT_WARN)
    parser.add_argument("--fail", type=int, default=DEFAULT_FAIL)
    parser.add_argument("--marker", default=DEFAULT_MARKER)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, cwd: Path | None = None) -> int:
    args = parse_args(argv)
    root = cwd or Path(__file__).resolve().parents[1]

    base_sha = merge_base(root, args.base)
    if base_sha is None:
        print(f"Diff-size check skipped: no merge-base vs {args.base}.")
        return 0

    files = changed_files(root, base_sha)
    count = len(files)
    marker_present = count > args.fail and range_has_marker(root, base_sha, args.marker)
    verdict = evaluate(count, args.warn, args.fail, marker_present)

    print(f"Diff size: {count} file(s) changed vs {args.base} ({base_sha[:8]}).")

    if verdict == "fail":
        print(
            f"{count} files changed exceeds the {args.fail}-file "
            "blast-radius budget. Decompose the change into independently "
            "verifiable chunks (.agents/skills/epic-chunk) or get explicit "
            f'approval and mark a commit message with "{args.marker}".',
            file=sys.stderr,
        )
        return 1
    if verdict == "warn":
        print(
            f"{count} files changed is above the {args.warn}-file advisory "
            "budget - consider chunking before this grows further.",
            file=sys.stderr,
        )
        return 0
    print("Diff-size check OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

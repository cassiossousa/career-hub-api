#!/usr/bin/env python3
"""Detect filename casing mismatches between the git index and disk.

Windows' case-insensitive filesystem hides case-only renames that break Linux
CI. Compares `git ls-files` casing against on-disk casing.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", ".venv", "mutants", ".mutmut", "__pycache__", "backups"}


def _git_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True)
    return [p for p in out.stdout.decode("utf-8").split("\0") if p]


def _disk_files() -> dict[str, str]:
    """Map lowercase relative path -> actual on-disk casing."""
    found: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            full = Path(dirpath) / name
            rel = full.relative_to(ROOT).as_posix()
            key = rel.lower()
            if key in found and found[key] != rel:
                print(f"Case collision on disk: '{found[key]}' vs '{rel}'")
                sys.exit(1)
            found[key] = rel
    return found


def main() -> int:
    git_files = _git_files()
    disk = _disk_files()
    problems: list[str] = []
    for tracked in git_files:
        actual = disk.get(tracked.lower())
        if actual is None:
            problems.append(f"tracked file missing on disk: {tracked}")
        elif actual != tracked:
            problems.append(f"case mismatch: git='{tracked}' disk='{actual}'")
    if problems:
        print("Case-sensitivity violations:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print(f"Case-sensitivity check passed ({len(git_files)} tracked files).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

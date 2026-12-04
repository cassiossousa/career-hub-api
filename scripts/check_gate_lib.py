#!/usr/bin/env python3
"""Shared helpers for the ``check_*.py`` AST/tokenize gates.

Keeps the scan-loop, baseline-parsing, and ``--root``/``--baseline`` CLI
boilerplate in one place so pylint's duplicate-code gate does not fire on
the gate scripts themselves.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def git(*args: str) -> str:
    """Run ``git <args>`` at the repo root; return stdout."""
    out = subprocess.run(["git", *args], cwd=REPO_ROOT, check=True, capture_output=True, text=True)
    return out.stdout


def merge_base() -> str | None:
    """Merge-base of HEAD against the first available main ref."""
    for ref in ("origin/main", "origin/HEAD", "main"):
        try:
            if base := git("merge-base", "HEAD", ref).strip():
                return base
        except subprocess.CalledProcessError:
            pass
    return None


def split_paths(out: str) -> set[str]:
    """Normalize ``git`` path-list output to a set of repo-relative posix paths."""
    return {line.strip().replace("\\", "/") for line in out.splitlines() if line.strip()}


def iter_python_files(
    root: Path,
    scan_dirs: tuple[str, ...],
    self_exclude: frozenset[str] | set[str],
) -> Iterator[tuple[str, Path]]:
    """Yield ``(relpath, path)`` for every ``*.py`` under the scan dirs."""
    for scan_dir in scan_dirs:
        base = root / scan_dir
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.py")):
            rel = path.relative_to(root).as_posix()
            if rel in self_exclude:
                continue
            yield rel, path


def iter_baseline_lines(path: Path) -> Iterator[str]:
    """Yield non-empty, non-comment lines of a baseline file."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            yield line


def cli_paths(default_baseline: Path | None = None) -> tuple[Path, Path | None]:
    """Parse ``--root <dir>`` and optional ``--baseline <file>`` arguments."""
    argv = sys.argv
    root = Path(argv[argv.index("--root") + 1]) if "--root" in argv else REPO_ROOT
    baseline = (
        Path(argv[argv.index("--baseline") + 1]) if "--baseline" in argv else default_baseline
    )
    return root, baseline


@dataclass(frozen=True, slots=True)
class BaselineDiffMessages:
    """Header/summary strings for ``report_baseline_diff``."""

    added: str
    reduced: str
    summary: str


def report_baseline_diff(
    added: list[str],
    reduced: list[str],
    messages: BaselineDiffMessages,
) -> int:
    """Shared added/reduced reporting for baseline-backed ``check_*`` gates."""
    if added:
        print(messages.added, file=sys.stderr)
        for line in added:
            print(line, file=sys.stderr)
        return 1
    if reduced:
        print(messages.reduced)
        for line in reduced:
            print(line)
    print(messages.summary)
    return 0


def baseline_main(check: Callable[[Path, Path], int], default_baseline: Path) -> int:
    """Shared ``main()`` body for baseline-backed ``check_*.py`` gates."""
    root, baseline = cli_paths(default_baseline)
    if baseline is None:
        baseline = default_baseline
    return check(root, baseline)

#!/usr/bin/env python3
"""Single-unmerged-migration gate.

At most one Alembic revision may be unmerged at a time: the diff against the
merge-base with ``origin/main`` (plus uncommitted/staged/untracked changes)
may add no more than one ``.py`` file under ``alembic/versions/``. Land the
pending migration before authoring the next — see ADR 0014.

Requires a base ref (``origin/main``, ``origin/HEAD``, or ``main``). When none
resolves — e.g. CI's shallow checkout or a fresh clone — the check prints a
skip notice and exits 0; the authoritative run is the local pre-push
``verify_all`` hook, which always has full history.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSIONS_DIR = "alembic/versions/"
MAX_UNMERGED_MIGRATIONS = 1


def _git(*args: str) -> str:
    out = subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True)
    return out.stdout


def _merge_base() -> str | None:
    for ref in ("origin/main", "origin/HEAD", "main"):
        try:
            base = _git("merge-base", "HEAD", ref).strip()
        except subprocess.CalledProcessError:
            continue
        if base:
            return base
    return None


def _is_revision_file(path: str) -> bool:
    name = Path(path).name
    return path.startswith(VERSIONS_DIR) and name.endswith(".py") and not name.startswith("_")


def _unmerged_migrations(base: str) -> set[str]:
    added: set[str] = set()
    for ref in (f"{base}...HEAD", "HEAD"):
        out = _git("diff", "--name-only", "--diff-filter=A", ref, "--", VERSIONS_DIR)
        added.update(line for line in out.splitlines() if _is_revision_file(line))
    untracked = _git("ls-files", "--others", "--exclude-standard", "--", VERSIONS_DIR)
    added.update(line for line in untracked.splitlines() if _is_revision_file(line))
    return added


def main() -> int:
    base = _merge_base()
    if base is None:
        print(
            "No base ref (origin/main) found; single-migration check skipped. "
            "Enforcement happens locally via the pre-push verify_all hook."
        )
        return 0

    migrations = sorted(_unmerged_migrations(base))
    if len(migrations) > MAX_UNMERGED_MIGRATIONS:
        print(
            f"FAIL: {len(migrations)} unmerged migration files " f"(max {MAX_UNMERGED_MIGRATIONS}):"
        )
        for path in migrations:
            print(f"  - {path}")
        print("Land the pending migration(s) before authoring the next — " "see ADR 0014.")
        return 1
    print(f"Single-migration check passed ({len(migrations)} unmerged revision file(s)).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

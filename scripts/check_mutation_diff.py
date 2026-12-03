#!/usr/bin/env python3
"""Diff-scoped mutation gate.

Runs mutmut only when files under src/job_tracker_api changed relative to the
merge-base with origin/main (plus uncommitted/untracked changes). mutmut is
POSIX-only, so on Windows this prints a skip notice and exits 0 — the
authoritative run happens in CI (Linux) and WSL.

`mutmut run` always exits 0, so the gate parses `mutmut export-cicd-stats`
and enforces a kill-rate floor. See .agents/context/0006.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_PREFIX = "src/job_tracker_api/"
MUTATION_SCORE_FLOOR = 0.80


def _git(*args: str) -> str:
    out = subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True)
    return out.stdout


def _changed_source_files() -> list[str]:
    changed: set[str] = set()
    base = _git("merge-base", "HEAD", "origin/main").strip() or "HEAD~1"
    for ref in (f"{base}...HEAD", "HEAD"):
        out = _git("diff", "--name-only", ref)
        changed.update(line for line in out.splitlines() if line.endswith(".py"))
    untracked = _git("ls-files", "--others", "--exclude-standard")
    changed.update(line for line in untracked.splitlines() if line.endswith(".py"))
    return sorted(p for p in changed if p.startswith(SRC_PREFIX))


def _score_stats() -> int:
    """Export mutmut stats and enforce the kill-rate floor."""
    subprocess.run(
        [sys.executable, "-m", "mutmut", "export-cicd-stats"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    stats_path = ROOT / "mutants" / "mutmut-cicd-stats.json"
    stats = json.loads(stats_path.read_text(encoding="utf-8"))
    killed = int(stats.get("killed", 0))
    survived = int(stats.get("survived", 0))
    total = killed + survived
    score = killed / total if total else 1.0

    print(f"Mutation stats: killed={killed} survived={survived} score={score:.1%}")
    if killed < 1:
        print("FAIL: mutation run killed zero mutants (runner may be broken).", file=sys.stderr)
        return 1
    if score < MUTATION_SCORE_FLOOR:
        print(
            f"FAIL: mutation score {score:.1%} below floor {MUTATION_SCORE_FLOOR:.0%}.",
            file=sys.stderr,
        )
        return 1
    return 0


def main() -> int:
    changed = _changed_source_files()
    if not changed:
        print("No changes under src/job_tracker_api; mutation check skipped.")
        return 0

    print(f"Changed source files: {', '.join(changed)}")

    if sys.platform == "win32":
        print(
            "mutmut is POSIX-only; skipping on Windows. "
            "The authoritative mutation run happens in CI (Linux) and WSL."
        )
        return 0

    run = subprocess.run([sys.executable, "-m", "mutmut", "run"], cwd=ROOT)
    if run.returncode != 0:
        print("mutmut run failed", file=sys.stderr)
        return run.returncode
    return _score_stats()


if __name__ == "__main__":
    raise SystemExit(main())

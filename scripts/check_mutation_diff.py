#!/usr/bin/env python3
"""Diff-scoped mutation gate.

Runs mutmut only when files under src/job_tracker_api changed relative to the
merge-base with origin/main (plus uncommitted/untracked changes). mutmut is
POSIX-only, so on Windows this prints a skip notice and exits 0 — the
authoritative run happens in CI (Linux) and WSL.

`mutmut run` always exits 0, so the gate parses `mutmut export-cicd-stats`
and enforces a kill-rate floor. See .agents/context/0006.

CI shards the run: `--shard i/n` tests a round-robin subset of changed files
and writes `mutation-stats/mutmut-cicd-stats-shard-i.json`; `--aggregate DIR`
sums those files and enforces the global floor. Local runs (no flags) keep
the single-job behavior.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_PREFIX = "src/job_tracker_api/"
MUTATION_SCORE_FLOOR = 0.80
STATS_DIR = ROOT / "mutation-stats"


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


def _mutant_patterns(changed: list[str]) -> list[str]:
    """fnmatch patterns scoping ``mutmut run`` to mutants in changed files.

    Mutant keys are ``<module>.<mangled_func>__mutmut_<n>``; restricting the
    run keeps the job inside the CI timeout — an unfiltered run mutates all
    of ``src/job_tracker_api`` and cannot finish.
    """
    patterns: list[str] = []
    for path in changed:
        module = path[len("src/") : -len(".py")].replace("/", ".").removesuffix(".__init__")
        patterns.append(f"{module}.*")
    return patterns


def _export_stats() -> None:
    subprocess.run(
        [sys.executable, "-m", "mutmut", "export-cicd-stats"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )


def _enforce_floor(killed: int, survived: int) -> int:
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


def _read_mutmut_stats() -> dict[str, int]:
    stats_path = ROOT / "mutants" / "mutmut-cicd-stats.json"
    stats = json.loads(stats_path.read_text(encoding="utf-8"))
    return {
        "killed": int(stats.get("killed", 0)),
        "survived": int(stats.get("survived", 0)),
    }


def _score_stats() -> int:
    """Export mutmut stats and enforce the kill-rate floor (local mode)."""
    _export_stats()
    stats = _read_mutmut_stats()
    return _enforce_floor(stats["killed"], stats["survived"])


def _parse_shard(value: str) -> tuple[int, int]:
    index_s, _, total_s = value.partition("/")
    try:
        index, total = int(index_s), int(total_s)
    except ValueError:
        raise ValueError(f"invalid shard spec {value!r}; expected i/n") from None
    if total < 1 or not 0 <= index < total:
        raise ValueError(f"invalid shard spec {value!r}; expected i/n with 0 <= i < n")
    return index, total


def _write_shard_stats(index: int, payload: Mapping[str, object]) -> None:
    STATS_DIR.mkdir(exist_ok=True)
    (STATS_DIR / f"mutmut-cicd-stats-shard-{index}.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )


def _skipped_shard_stats(index: int) -> None:
    """Every shard emits a stats file so artifact download never comes up empty."""
    _write_shard_stats(index, {"killed": 0, "survived": 0, "skipped": True})


def _aggregate_stats(stats_dir: Path) -> int:
    """Sum per-shard mutmut stats and enforce the global kill-rate floor."""
    killed = survived = 0
    found = False
    for path in sorted(stats_dir.glob("mutmut-cicd-stats-shard-*.json")):
        stats = json.loads(path.read_text(encoding="utf-8"))
        if stats.get("skipped"):
            continue
        killed += int(stats.get("killed", 0))
        survived += int(stats.get("survived", 0))
        found = True
    if not found:
        print("No mutation shard stats found; nothing to score.")
        return 0
    return _enforce_floor(killed, survived)


def _select_shard_files(shard: str | None) -> tuple[list[str], int | None] | None:
    """Resolve the changed files for this run.

    Returns ``(files, shard_index)`` — ``shard_index`` is None outside shard
    mode — or None when there is nothing to mutate (no src changes, or an
    empty shard subset, which still emits a skipped stats file).
    """
    changed = _changed_source_files()
    if shard is None:
        if not changed:
            print("No changes under src/job_tracker_api; mutation check skipped.")
            return None
        return changed, None
    index, total = _parse_shard(shard)
    subset = changed[index::total]
    if not subset:
        print(f"Shard {index}/{total} has no changed files; writing empty stats.")
        _skipped_shard_stats(index)
        return None
    print(f"Shard {index}/{total}: {len(subset)} of {len(changed)} changed files")
    return subset, index


def _finish_run(shard_index: int | None) -> int:
    if shard_index is not None:
        _export_stats()
        _write_shard_stats(shard_index, _read_mutmut_stats())
        return 0
    return _score_stats()


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--shard",
        metavar="I/N",
        help="test a round-robin subset of changed files and write shard stats",
    )
    parser.add_argument(
        "--aggregate",
        metavar="DIR",
        type=Path,
        help="sum shard stats from DIR and enforce the kill-rate floor",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.aggregate is not None:
        return _aggregate_stats(args.aggregate)

    selected = _select_shard_files(args.shard)
    if selected is None:
        return 0
    changed, shard_index = selected

    print(f"Changed source files: {', '.join(changed)}")

    if sys.platform == "win32":
        print(
            "mutmut is POSIX-only; skipping on Windows. "
            "The authoritative mutation run happens in CI (Linux) and WSL."
        )
        return 0

    run = subprocess.run(
        [sys.executable, "-m", "mutmut", "run", *_mutant_patterns(changed)], cwd=ROOT
    )
    if run.returncode != 0:
        print("mutmut run failed", file=sys.stderr)
        return run.returncode
    return _finish_run(shard_index)


if __name__ == "__main__":
    raise SystemExit(main())

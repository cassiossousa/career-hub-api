"""Coverage for the diff-scoped mutation gate (scripts/check_mutation_diff.py)."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Unpack
from unittest.mock import MagicMock

import pytest

from scripts import check_mutation_diff as cmd
from scripts.check_mutation_diff import (
    _aggregate_stats,
    _export_stats,
    _mutant_patterns,
    _parse_shard,
    _read_mutmut_stats,
    _score_stats,
    _write_shard_stats,
)


def test_mutant_patterns_map_changed_modules() -> None:
    assert _mutant_patterns(
        [
            "src/job_tracker_api/domain/matching_bm25.py",
            "src/job_tracker_api/services/requirement_extract_llm_parse.py",
        ]
    ) == [
        "job_tracker_api.domain.matching_bm25.*",
        "job_tracker_api.services.requirement_extract_llm_parse.*",
    ]


def test_mutant_patterns_init_uses_parent_module() -> None:
    assert _mutant_patterns(["src/job_tracker_api/domain/__init__.py"]) == [
        "job_tracker_api.domain.*"
    ]


def test_parse_shard_valid() -> None:
    assert _parse_shard("0/4") == (0, 4)
    assert _parse_shard("3/4") == (3, 4)


@pytest.mark.parametrize("bad", ["4/4", "-1/4", "0/0", "x/4", "0"])
def test_parse_shard_rejects_invalid(bad: str) -> None:
    with pytest.raises(ValueError, match="invalid shard spec"):
        _parse_shard(bad)


def _fake_git(files: dict[str, str]) -> Callable[[Unpack[tuple[str, ...]]], str]:
    def fake(*args: str) -> str:
        if args[0] == "merge-base":
            return "base123\n"
        if args[0] == "diff":
            return files.get(args[-1], "")
        return ""

    return fake


def _run_main(
    monkeypatch: pytest.MonkeyPatch,
    *,
    platform: str,
    diff_files: dict[str, str],
    argv: list[str] | None = None,
) -> tuple[list[list[str]], list[tuple[int, dict[str, object]]]]:
    calls: list[list[str]] = []
    writes: list[tuple[int, dict[str, object]]] = []
    monkeypatch.setattr(cmd, "_git", _fake_git(diff_files))
    monkeypatch.setattr(sys, "platform", platform)

    def fake_run(args: list[str], **kwargs: object) -> MagicMock:
        calls.append(args)
        return MagicMock(returncode=0)

    def record_write(index: int, payload: dict[str, object]) -> None:
        writes.append((index, payload))

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(cmd, "_score_stats", lambda: 0)
    monkeypatch.setattr(cmd, "_export_stats", lambda: None)
    monkeypatch.setattr(cmd, "_read_mutmut_stats", lambda: {"killed": 3, "survived": 1})
    monkeypatch.setattr(cmd, "_write_shard_stats", record_write)
    assert cmd.main(argv or []) == 0
    return calls, writes


def test_main_runs_mutmut_with_changed_module_patterns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls, _ = _run_main(
        monkeypatch,
        platform="linux",
        diff_files={
            "base123...HEAD": "src/job_tracker_api/domain/matching_bm25.py\nREADME.md\n",
            "HEAD": "",
        },
    )
    mutmut_calls = [c for c in calls if "-m" in c and "mutmut" in c]
    assert len(mutmut_calls) == 1
    assert "job_tracker_api.domain.matching_bm25.*" in mutmut_calls[0]


def test_main_skips_mutmut_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    calls, _ = _run_main(
        monkeypatch,
        platform="win32",
        diff_files={"base123...HEAD": "src/job_tracker_api/domain/matching_bm25.py\n"},
    )
    assert not any("mutmut" in c for c in calls)


def test_main_skips_when_no_source_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    calls, _ = _run_main(
        monkeypatch,
        platform="linux",
        diff_files={"base123...HEAD": "README.md\n", "HEAD": ""},
    )
    assert calls == []


_TWO_FILES = {
    "base123...HEAD": ("src/job_tracker_api/domain/alpha.py\nsrc/job_tracker_api/domain/beta.py\n"),
    "HEAD": "",
}


def test_main_shard_scopes_mutmut_to_subset(monkeypatch: pytest.MonkeyPatch) -> None:
    calls, written = _run_main(
        monkeypatch,
        platform="linux",
        diff_files=_TWO_FILES,
        argv=["--shard", "0/2"],
    )
    mutmut_calls = [c for c in calls if "-m" in c and "mutmut" in c]
    assert len(mutmut_calls) == 1
    assert "job_tracker_api.domain.alpha.*" in mutmut_calls[0]
    assert "job_tracker_api.domain.beta.*" not in mutmut_calls[0]
    assert written == [(0, {"killed": 3, "survived": 1})]


def test_main_shard_one_skips_when_subset_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls, written = _run_main(
        monkeypatch,
        platform="linux",
        diff_files={
            "base123...HEAD": "src/job_tracker_api/domain/alpha.py\n",
            "HEAD": "",
        },
        argv=["--shard", "1/2"],
    )
    assert not any("mutmut" in c for c in calls)
    assert written == [(1, {"killed": 0, "survived": 0, "skipped": True})]


def test_main_shard_writes_skipped_stats_when_no_source_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls, written = _run_main(
        monkeypatch,
        platform="linux",
        diff_files={"base123...HEAD": "README.md\n", "HEAD": ""},
        argv=["--shard", "2/4"],
    )
    assert not any("mutmut" in c for c in calls)
    assert written == [(2, {"killed": 0, "survived": 0, "skipped": True})]


def _write_stats(stats_dir: Path, name: str, killed: int, survived: int) -> None:
    stats_dir.mkdir(parents=True, exist_ok=True)
    (stats_dir / name).write_text(
        json.dumps({"killed": killed, "survived": survived}), encoding="utf-8"
    )


def test_aggregate_stats_sums_shards_and_enforces_floor(tmp_path: Path) -> None:
    _write_stats(tmp_path, "mutmut-cicd-stats-shard-0.json", killed=7, survived=1)
    _write_stats(tmp_path, "mutmut-cicd-stats-shard-1.json", killed=1, survived=3)
    # 8 killed / 12 total = 66.7% < 80% floor
    assert _aggregate_stats(tmp_path) == 1


def test_aggregate_stats_passes_at_floor(tmp_path: Path) -> None:
    _write_stats(tmp_path, "mutmut-cicd-stats-shard-0.json", killed=8, survived=2)
    assert _aggregate_stats(tmp_path) == 0


def test_aggregate_stats_fails_when_nothing_killed(tmp_path: Path) -> None:
    _write_stats(tmp_path, "mutmut-cicd-stats-shard-0.json", killed=0, survived=5)
    assert _aggregate_stats(tmp_path) == 1


def test_aggregate_stats_empty_dir_passes(tmp_path: Path) -> None:
    assert _aggregate_stats(tmp_path) == 0


def _write_raw_stats(stats_dir: Path, name: str, payload: dict[str, object]) -> None:
    stats_dir.mkdir(parents=True, exist_ok=True)
    (stats_dir / name).write_text(json.dumps(payload), encoding="utf-8")


def test_aggregate_stats_ignores_skipped_shards(tmp_path: Path) -> None:
    _write_raw_stats(
        tmp_path, "mutmut-cicd-stats-shard-0.json", {"killed": 0, "survived": 0, "skipped": True}
    )
    _write_stats(tmp_path, "mutmut-cicd-stats-shard-1.json", killed=8, survived=2)
    assert _aggregate_stats(tmp_path) == 0


def test_aggregate_stats_all_skipped_passes(tmp_path: Path) -> None:
    _write_raw_stats(
        tmp_path, "mutmut-cicd-stats-shard-0.json", {"killed": 0, "survived": 0, "skipped": True}
    )
    _write_raw_stats(
        tmp_path, "mutmut-cicd-stats-shard-1.json", {"killed": 0, "survived": 0, "skipped": True}
    )
    assert _aggregate_stats(tmp_path) == 0


def test_aggregate_stats_unmarked_zero_run_fails(tmp_path: Path) -> None:
    # A shard that ran mutmut but scored 0/0 is real data — same as local mode
    # failing on killed < 1 — unlike an empty-subset shard marked skipped.
    _write_stats(tmp_path, "mutmut-cicd-stats-shard-0.json", killed=0, survived=0)
    assert _aggregate_stats(tmp_path) == 1


def test_export_stats_invokes_mutmut(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(args: list[str], **kwargs: object) -> MagicMock:
        calls.append(args)
        return MagicMock(returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    _export_stats()
    assert calls == [[sys.executable, "-m", "mutmut", "export-cicd-stats"]]


def test_read_mutmut_stats_parses_counts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mutants = tmp_path / "mutants"
    mutants.mkdir()
    (mutants / "mutmut-cicd-stats.json").write_text(
        json.dumps({"killed": 4, "survived": 2, "no_tests": 9}), encoding="utf-8"
    )
    monkeypatch.setattr(cmd, "ROOT", tmp_path)
    assert _read_mutmut_stats() == {"killed": 4, "survived": 2}


def test_score_stats_enforces_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cmd, "_export_stats", lambda: None)
    monkeypatch.setattr(cmd, "_read_mutmut_stats", lambda: {"killed": 1, "survived": 0})
    assert _score_stats() == 0


def test_write_shard_stats_writes_payload(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cmd, "STATS_DIR", tmp_path)
    _write_shard_stats(2, {"killed": 1, "survived": 0})
    written = json.loads((tmp_path / "mutmut-cicd-stats-shard-2.json").read_text(encoding="utf-8"))
    assert written == {"killed": 1, "survived": 0}


def test_main_aggregate_delegates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Path] = []

    def record(p: Path) -> int:
        seen.append(p)
        return 0

    monkeypatch.setattr(cmd, "_aggregate_stats", record)
    monkeypatch.setattr(cmd, "_git", _fake_git({}))
    assert cmd.main(["--aggregate", str(tmp_path)]) == 0
    assert seen == [tmp_path]

"""Tests for scripts/check_diff_coverage.py — diff/coverage intersection logic.

Run with ``pytest tests/scripts/test_check_diff_coverage.py``.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from scripts import check_diff_coverage as gate
from scripts import check_gate_lib as gate_lib
from scripts.check_diff_coverage import (
    FileCoverage,
    evaluate,
    load_coverage,
    parse_diff_lines,
)


def _coverage_json(root: Path, files: dict[str, dict[str, list[int]]]) -> Path:
    path = root / "coverage.json"
    path.write_text(json.dumps({"files": files}), encoding="utf-8")
    return path


class TestParseDiffLines:
    def test_single_hunk_new_lines(self) -> None:
        diff = (
            "diff --git a/src/job_tracker_api/a.py b/src/job_tracker_api/a.py\n"
            "--- a/src/job_tracker_api/a.py\n"
            "+++ b/src/job_tracker_api/a.py\n"
            "@@ -10,0 +11,3 @@ def f():\n"
            "+x = 1\n"
            "+y = 2\n"
            "+z = 3\n"
        )
        assert parse_diff_lines(diff) == {"src/job_tracker_api/a.py": {11, 12, 13}}

    def test_modified_lines_count_as_changed(self) -> None:
        diff = (
            "+++ b/src/job_tracker_api/a.py\n"
            "@@ -5,2 +5,2 @@\n"
            "-old = 1\n"
            "+new = 1\n"
            "-old2 = 2\n"
            "+new2 = 2\n"
        )
        assert parse_diff_lines(diff) == {"src/job_tracker_api/a.py": {5, 6}}

    def test_dev_null_and_non_py_ignored(self) -> None:
        diff = (
            "+++ /dev/null\n"
            "@@ -0,0 +1,2 @@\n"
            "+gone\n"
            "+++ b/docs/readme.md\n"
            "@@ -0,0 +1,1 @@\n"
            "+doc\n"
        )
        # /dev/null resets current; the .md hunk still parses but evaluate
        # filters by SRC_PREFIX downstream.
        assert parse_diff_lines(diff)["docs/readme.md"] == {1}

    def test_malformed_hunk_headers_are_skipped(self) -> None:
        diff = (
            "+++ b/src/job_tracker_api/a.py\n"
            "@@ -1,2 @@\n"
            "@@ -1,1 +x,1 @@\n"
            "@@ -1,1 +1,2 @@\n"
            "+added\n"
        )
        assert parse_diff_lines(diff) == {"src/job_tracker_api/a.py": {1, 2}}


class TestLoadCoverage:
    def test_reads_executed_and_missing(self, tmp_path: Path) -> None:
        path = _coverage_json(
            tmp_path,
            {
                "src/job_tracker_api/a.py": {
                    "executed_lines": [1, 2],
                    "missing_lines": [3],
                }
            },
        )
        cov = load_coverage(path)
        assert cov["src/job_tracker_api/a.py"].executed == frozenset({1, 2})
        assert cov["src/job_tracker_api/a.py"].missing == frozenset({3})

    def test_missing_file_returns_empty(self, tmp_path: Path) -> None:
        assert load_coverage(tmp_path / "nope.json") == {}


class TestEvaluate:
    def _cov(self, executed: list[int], missing: list[int]) -> FileCoverage:
        return FileCoverage(frozenset(executed), frozenset(missing))

    def test_all_changed_lines_covered(self) -> None:
        changed = {"src/job_tracker_api/a.py": {1, 2}}
        coverage = {"src/job_tracker_api/a.py": self._cov([1, 2], [3])}
        result = evaluate(changed, coverage)
        assert result.covered == 2
        assert result.total == 2
        assert result.uncovered == {}

    def test_uncovered_changed_line_reported(self) -> None:
        changed = {"src/job_tracker_api/a.py": {1, 3}}
        coverage = {"src/job_tracker_api/a.py": self._cov([1], [3])}
        result = evaluate(changed, coverage)
        assert result.covered == 1
        assert result.total == 2
        assert result.uncovered == {"src/job_tracker_api/a.py": [3]}

    def test_non_executable_changed_lines_ignored(self) -> None:
        # Line 9 is a comment/blank - neither executed nor missing.
        changed = {"src/job_tracker_api/a.py": {1, 9}}
        coverage = {"src/job_tracker_api/a.py": self._cov([1], [])}
        result = evaluate(changed, coverage)
        assert result.covered == 1
        assert result.total == 1

    def test_file_absent_from_coverage_skipped(self) -> None:
        changed = {"src/job_tracker_api/a.py": {1}}
        result = evaluate(changed, {})
        assert result.total == 0
        assert result.uncovered == {}


class TestChangedLineMap:
    def test_combines_diff_and_untracked_py(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            gate,
            "_git",
            lambda *args: (
                "+++ b/src/job_tracker_api/a.py\n@@ -1,0 +2,1 @@\n+x = 1\n"
                if args[0] == "diff"
                else "src/job_tracker_api/new.py\nscripts/tool.py\n"
            ),
        )
        (tmp_path / "src/job_tracker_api").mkdir(parents=True)
        (tmp_path / "src/job_tracker_api/new.py").write_text("a = 1\nb = 2\n", encoding="utf-8")
        changed = gate.changed_line_map("base", root=tmp_path)
        assert changed["src/job_tracker_api/a.py"] == {2}
        assert changed["src/job_tracker_api/new.py"] == {1, 2}
        assert "scripts/tool.py" not in changed

    def test_merge_base_falls_back_through_refs(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[tuple[str, ...]] = []

        def fake_git(*args: str) -> str:
            calls.append(args)
            if args[1] == "origin/HEAD":
                raise subprocess.CalledProcessError(1, args)
            return "deadbeef\n"

        monkeypatch.setattr(gate_lib, "git", fake_git)
        assert gate.merge_base() == "deadbeef"
        assert calls[0] == ("merge-base", "HEAD", "origin/main")


class TestMain:
    def test_no_base_ref_skips(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(gate, "merge_base", lambda: None)
        assert gate.main([]) == 0

    def test_missing_coverage_artifact_skips(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(gate, "merge_base", lambda: "base")
        assert gate.main(["--coverage", str(tmp_path / "nope.json")]) == 0

    def test_uncovered_changed_line_fails(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(gate, "merge_base", lambda: "base")
        monkeypatch.setattr(
            gate,
            "_git",
            lambda *args: (
                "+++ b/src/job_tracker_api/a.py\n@@ -1,0 +2,1 @@\n+x = 1\n"
                if args[0] == "diff"
                else ""
            ),
        )
        cov = _coverage_json(
            tmp_path,
            {"src/job_tracker_api/a.py": {"executed_lines": [1], "missing_lines": [2]}},
        )
        assert gate.main(["--coverage", str(cov)]) == 1

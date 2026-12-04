"""Tests for scripts/check_diff_coverage.py — diff/coverage intersection logic.

Run with ``pytest tests/scripts/test_check_diff_coverage.py``.
"""

from __future__ import annotations

import json
from pathlib import Path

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

    def test_windows_separators_normalize_to_posix(self, tmp_path: Path) -> None:
        path = _coverage_json(
            tmp_path,
            {"src\\job_tracker_api\\a.py": {"executed_lines": [1], "missing_lines": []}},
        )
        cov = load_coverage(path)
        assert "src/job_tracker_api/a.py" in cov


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

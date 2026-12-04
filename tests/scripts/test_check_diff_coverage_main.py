"""Git-fixture and ``main()`` tests for scripts/check_diff_coverage.py.

Split from test_check_diff_coverage.py to stay under the module-length
gate; the canonical mapped spec keeps the pure-function tests.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from scripts import check_diff_coverage as gate
from scripts import check_gate_lib as gate_lib


def _coverage_json(root: Path, files: dict[str, dict[str, list[int]]]) -> Path:
    path = root / "coverage.json"
    path.write_text(json.dumps({"files": files}), encoding="utf-8")
    return path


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
                else "src/job_tracker_api/new.py\nalembic/versions/x.py\n"
            ),
        )
        (tmp_path / "src/job_tracker_api").mkdir(parents=True)
        (tmp_path / "src/job_tracker_api/new.py").write_text("a = 1\nb = 2\n", encoding="utf-8")
        changed = gate.changed_line_map("base", root=tmp_path)
        assert changed["src/job_tracker_api/a.py"] == {2}
        assert changed["src/job_tracker_api/new.py"] == {1, 2}
        assert "alembic/versions/x.py" not in changed

    def test_scripts_prefix_counts_as_covered(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            gate,
            "_git",
            lambda *args: (
                "+++ b/scripts/check_x.py\n@@ -1,0 +2,1 @@\n+x = 1\n" if args[0] == "diff" else ""
            ),
        )
        changed = gate.changed_line_map("base", root=Path("."))
        assert changed["scripts/check_x.py"] == {2}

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
        missing = tmp_path / "nope.json"
        assert (
            gate.main(
                [
                    "--coverage",
                    str(missing),
                    "--scripts-coverage",
                    str(missing),
                ]
            )
            == 0
        )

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

    def test_no_executable_changed_lines_passes(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(gate, "merge_base", lambda: "base")
        monkeypatch.setattr(
            gate,
            "_git",
            lambda *args: (
                "+++ b/src/job_tracker_api/a.py\n@@ -1,0 +5,1 @@\n+x = 1\n"
                if args[0] == "diff"
                else ""
            ),
        )
        cov = _coverage_json(
            tmp_path,
            {"src/job_tracker_api/a.py": {"executed_lines": [], "missing_lines": []}},
        )
        assert gate.main(["--coverage", str(cov)]) == 0

    def test_scripts_coverage_artifact_merges(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(gate, "merge_base", lambda: "base")
        monkeypatch.setattr(
            gate,
            "_git",
            lambda *args: (
                "+++ b/scripts/check_x.py\n@@ -1,0 +2,1 @@\n+x = 1\n" if args[0] == "diff" else ""
            ),
        )
        src_cov = _coverage_json(tmp_path, {})
        scripts_cov = tmp_path / "scripts-coverage.json"
        scripts_cov.write_text(
            json.dumps(
                {
                    "files": {
                        "scripts/check_x.py": {
                            "executed_lines": [1],
                            "missing_lines": [2],
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        assert gate.main(["--coverage", str(src_cov), "--scripts-coverage", str(scripts_cov)]) == 1

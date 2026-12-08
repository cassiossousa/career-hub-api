"""Tests for scripts/check_new_code_tests.py — allowlist, evaluate, git, main."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest

from scripts import check_new_code_tests as gate


def _write(root: Path, rel: str, source: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    return path


class TestAllowlist:
    def test_missing_file_is_empty(self, tmp_path: Path) -> None:
        entries, errors = gate.load_allowlist(tmp_path / "nope.json")
        assert entries == []
        assert errors == []

    def test_valid_entries(self, tmp_path: Path) -> None:
        path = _write(
            tmp_path, "a.json", json.dumps([{"path": "scripts/x.py", "reason": "ops tool"}])
        )
        entries, errors = gate.load_allowlist(path)
        assert errors == []
        assert entries == [gate.AllowlistEntry(path="scripts/x.py", reason="ops tool")]

    def test_empty_reason_is_error(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "a.json", json.dumps([{"path": "scripts/x.py", "reason": "  "}]))
        entries, errors = gate.load_allowlist(path)
        assert entries == []
        assert len(errors) == 1
        assert "reason" in errors[0]

    def test_non_list_top_level_is_error(self, tmp_path: Path) -> None:
        _, errors = gate.load_allowlist(_write(tmp_path, "a.json", json.dumps({"path": "x"})))
        assert errors


class TestEvaluate:
    def _allowlist(self, tmp_path: Path, entries: list[dict[str, str]]) -> Path:
        return _write(tmp_path, "allow.json", json.dumps(entries))

    def _eval(
        self, tmp_path: Path, changed: set[str], allowlist: Path | None = None
    ) -> tuple[list[str], list[str], int]:
        return gate.evaluate(
            changed, root=tmp_path, allowlist_file=allowlist or tmp_path / "missing.json"
        )

    def test_covered_script_passes(self, tmp_path: Path) -> None:
        _write(tmp_path, "tests/scripts/test_x.py", "def test_x():\n    assert True\n")
        failures, warnings, checked = self._eval(
            tmp_path, {"scripts/x.py", "tests/scripts/test_x.py"}
        )
        assert failures == []
        assert warnings == []
        assert checked == 1

    def test_uncovered_script_fails_with_expected_path(self, tmp_path: Path) -> None:
        failures, _, checked = self._eval(tmp_path, {"scripts/x.py"})
        assert checked == 1
        assert failures
        assert "scripts/x.py" in failures[0]
        assert "tests/scripts/test_x.py" in failures[0]

    def test_stub_test_does_not_cover(self, tmp_path: Path) -> None:
        _write(tmp_path, "tests/scripts/test_x.py", "def test_x():\n    pass\n")
        failures, _, _ = self._eval(tmp_path, {"scripts/x.py", "tests/scripts/test_x.py"})
        assert failures

    def test_src_covered_by_any_test_layer(self, tmp_path: Path) -> None:
        _write(tmp_path, "tests/contract/test_jobs_api.py", "def test_x():\n    assert True\n")
        failures, _, checked = self._eval(
            tmp_path,
            {"src/job_tracker_api/api/routes/jobs.py", "tests/contract/test_jobs_api.py"},
        )
        assert failures == []
        assert checked == 1

    def test_allowlist_exempts_and_warns_unmatched(self, tmp_path: Path) -> None:
        allow = self._allowlist(
            tmp_path,
            [
                {"path": "scripts/x.py", "reason": "manual ops tool"},
                {"path": "scripts/y.py", "reason": "entry matching nothing"},
            ],
        )
        failures, warnings, checked = self._eval(tmp_path, {"scripts/x.py"}, allow)
        assert failures == []
        assert checked == 1
        assert warnings == ["allowlist entry matched no target in this diff: scripts/y.py"]

    def test_allowlist_directory_prefix(self, tmp_path: Path) -> None:
        allow = self._allowlist(tmp_path, [{"path": "scripts/ops/", "reason": "dir"}])
        failures, _, _ = self._eval(tmp_path, {"scripts/ops/run.py"}, allow)
        assert failures == []

    def test_empty_reason_fails_gate(self, tmp_path: Path) -> None:
        allow = self._allowlist(tmp_path, [{"path": "scripts/x.py", "reason": ""}])
        failures, _, _ = self._eval(tmp_path, {"scripts/x.py"}, allow)
        assert failures
        assert "reason" in failures[0]


class TestChangedFiles:
    def test_includes_untracked_files(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_git(*args: str) -> str:
            return "scripts/new.py\n" if args[0] == "ls-files" else ""

        monkeypatch.setattr(gate, "_git", fake_git)
        assert gate.changed_files("base") == {"scripts/new.py"}

    def test_includes_committed_diff(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_git(*args: str) -> str:
            if args[0] == "diff" and args[-1] == "base...HEAD":
                return "src/job_tracker_api/domain/jobs.py\n"
            return ""

        monkeypatch.setattr(gate, "_git", fake_git)
        assert "src/job_tracker_api/domain/jobs.py" in gate.changed_files("base")


class TestMain:
    def test_no_base_ref_skips(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(gate, "_merge_base", lambda: None)
        assert gate.main([]) == 0
        assert "skipped" in capsys.readouterr().out

    def test_uncovered_target_fails(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(gate, "_merge_base", lambda: "base")
        monkeypatch.setattr(
            gate,
            "_git",
            lambda *args: "src/job_tracker_api/domain/jobs.py\n" if args[0] == "diff" else "",
        )
        assert gate.main([]) == 1
        out = capsys.readouterr().out
        assert "FAIL" in out
        assert "jobs.py" in out

    def test_staged_mode_never_resolves_a_base(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(
            gate,
            "_merge_base",
            lambda: pytest.fail("--staged must not resolve a merge-base"),
        )
        monkeypatch.setattr(gate, "staged_files", lambda: set())
        assert gate.main(["--staged"]) == 0
        assert "passed" in capsys.readouterr().out

    def test_staged_uncovered_target_fails(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(gate, "staged_files", lambda: {"src/job_tracker_api/domain/jobs.py"})
        assert gate.main(["--staged"]) == 1
        out = capsys.readouterr().out
        assert "FAIL" in out
        assert "jobs.py" in out

    def test_staged_covered_target_passes(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _write(
            tmp_path,
            "tests/unit/domain/test_jobs.py",
            "def test_jobs():\n    assert True\n",
        )
        monkeypatch.setattr(gate, "ROOT", tmp_path)
        monkeypatch.setattr(
            gate,
            "staged_files",
            lambda: {
                "src/job_tracker_api/domain/jobs.py",
                "tests/unit/domain/test_jobs.py",
            },
        )
        assert gate.main(["--staged", "--allowlist", str(tmp_path / "missing.json")]) == 0
        assert "passed" in capsys.readouterr().out

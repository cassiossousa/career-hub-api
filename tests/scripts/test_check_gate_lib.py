"""Tests for scripts/check_gate_lib.py shared gate helpers."""

from __future__ import annotations

import subprocess

import pytest

from scripts.check_gate_lib import (
    REPO_ROOT,
    BaselineDiffMessages,
    git,
    merge_base,
    report_baseline_diff,
    split_paths,
)

_MESSAGES = BaselineDiffMessages(
    added="NEW VIOLATIONS:",
    reduced="SHRUNK BASELINE:",
    summary="gate: clean",
)


def test_added_lines_fail_and_print_to_stderr(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = report_baseline_diff(["  a.py: 2 found, 1 baselined"], [], _MESSAGES)
    assert rc == 1
    captured = capsys.readouterr()
    assert "NEW VIOLATIONS:" in captured.err
    assert "a.py: 2 found, 1 baselined" in captured.err
    assert captured.out == ""


def test_reduced_lines_pass_and_print_to_stdout(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = report_baseline_diff([], ["  a.py: 0 found, 1 baselined"], _MESSAGES)
    assert rc == 0
    captured = capsys.readouterr()
    assert "SHRUNK BASELINE:" in captured.out
    assert "a.py: 0 found, 1 baselined" in captured.out
    assert "gate: clean" in captured.out


def test_clean_tree_prints_summary_only(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = report_baseline_diff([], [], _MESSAGES)
    assert rc == 0
    captured = capsys.readouterr()
    assert captured.out == "gate: clean\n"
    assert captured.err == ""


class TestGitPlumbing:
    def test_split_paths_normalizes_git_output(self) -> None:
        out = "src/a.py\r\n\r\nscripts\\b.py\n  src/c.py  \n"
        assert split_paths(out) == {"src/a.py", "scripts/b.py", "src/c.py"}

    def test_git_runs_at_repo_root(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[tuple[list[str], dict[str, object]]] = []

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            calls.append((cmd, kwargs))
            return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")

        monkeypatch.setattr(subprocess, "run", fake_run)
        assert git("status") == "ok\n"
        cmd, kwargs = calls[0]
        assert cmd == ["git", "status"]
        assert kwargs["cwd"] == REPO_ROOT

    def test_merge_base_returns_first_available_ref(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen: list[tuple[str, ...]] = []

        def fake_git(*args: str) -> str:
            seen.append(args)
            return "abc123\n"

        monkeypatch.setattr("scripts.check_gate_lib.git", fake_git)
        assert merge_base() == "abc123"
        assert seen == [("merge-base", "HEAD", "origin/main")]

    def test_merge_base_falls_back_past_missing_refs(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_git(*args: str) -> str:
            if args[-1] == "origin/main":
                raise subprocess.CalledProcessError(1, args)
            return "def456\n"

        monkeypatch.setattr("scripts.check_gate_lib.git", fake_git)
        assert merge_base() == "def456"

    def test_merge_base_none_when_no_ref_resolves(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_git(*args: str) -> str:
            raise subprocess.CalledProcessError(1, args)

        monkeypatch.setattr("scripts.check_gate_lib.git", fake_git)
        assert merge_base() is None

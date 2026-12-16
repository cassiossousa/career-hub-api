"""Tests for scripts/check_diff_size.py — blast-radius gate.

Run with ``pytest tests/scripts/test_check_diff_size.py``.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import check_diff_size as gate


class TestEvaluate:
    def test_ok_under_warn(self) -> None:
        assert gate.evaluate(5, 40, 120, False) == "ok"

    def test_warn_between_thresholds(self) -> None:
        assert gate.evaluate(50, 40, 120, False) == "warn"

    def test_fail_over_fail_without_marker(self) -> None:
        assert gate.evaluate(130, 40, 120, False) == "fail"

    def test_marker_suppresses_fail_to_warn(self) -> None:
        assert gate.evaluate(130, 40, 120, True) == "warn"


class TestParseArgs:
    def test_defaults(self) -> None:
        args = gate.parse_args([])
        assert args.base == "origin/main"
        assert args.warn == 40
        assert args.fail == 120
        assert args.marker == "large-change"

    def test_overrides(self) -> None:
        args = gate.parse_args(["--base", "HEAD~1", "--fail", "9"])
        assert args.base == "HEAD~1"
        assert args.fail == 9
        assert args.warn == 40


class TestGitWrappers:
    def test_merge_base_none_on_failure(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        def fake(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(["git", *args], 128, "", "")

        monkeypatch.setattr(gate, "run_git", fake)
        assert gate.merge_base(tmp_path, "origin/main") is None

    def test_changed_files_parses_stdout(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        def fake(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(["git", *args], 0, "a.py\n\nb.py\n", "")

        monkeypatch.setattr(gate, "run_git", fake)
        assert gate.changed_files(tmp_path, "abc123") == ["a.py", "b.py"]

    def test_range_has_marker(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        def fake_hit(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(["git", *args], 0, "feat: large-change x\n", "")

        monkeypatch.setattr(gate, "run_git", fake_hit)
        assert gate.range_has_marker(tmp_path, "abc", "large-change") is True

        def fake_miss(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(["git", *args], 0, "feat: plain\n", "")

        monkeypatch.setattr(gate, "run_git", fake_miss)
        assert gate.range_has_marker(tmp_path, "abc", "large-change") is False


class TestMain:
    def _stub(
        self,
        monkeypatch: pytest.MonkeyPatch,
        *,
        base_sha: str | None,
        files: list[str],
        marker: bool = False,
    ) -> None:
        def fake(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
            cmd = args[0]
            if cmd == "merge-base":
                if base_sha is None:
                    return subprocess.CompletedProcess(["git", *args], 1, "", "")
                return subprocess.CompletedProcess(["git", *args], 0, f"{base_sha}\n", "")
            if cmd == "diff":
                out = "".join(f"{f}\n" for f in files)
                return subprocess.CompletedProcess(["git", *args], 0, out, "")
            if cmd == "log":
                out = "large-change: ok\n" if marker else "plain\n"
                return subprocess.CompletedProcess(["git", *args], 0, out, "")
            raise AssertionError(f"unexpected git args: {args}")

        monkeypatch.setattr(gate, "run_git", fake)

    def test_missing_base_skips(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self._stub(monkeypatch, base_sha=None, files=[])
        assert gate.main(["--base", "origin/main"], cwd=tmp_path) == 0
        assert "skipped: no merge-base" in capsys.readouterr().out

    def test_over_fail_exits_1(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        self._stub(monkeypatch, base_sha="a" * 40, files=[f"f{i}.py" for i in range(5)])
        assert gate.main(["--base", "x", "--fail", "3"], cwd=tmp_path) == 1

    def test_marker_suppresses(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        self._stub(
            monkeypatch,
            base_sha="a" * 40,
            files=[f"f{i}.py" for i in range(5)],
            marker=True,
        )
        assert gate.main(["--base", "x", "--fail", "3"], cwd=tmp_path) == 0


def _git(repo: Path, *args: str) -> None:
    git = shutil.which("git")
    assert git is not None
    proc = subprocess.run(  # noqa: S603 - fixed argv: resolved git binary
        [git, *args], cwd=repo, capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr}")


def _commit(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(
        repo,
        "-c",
        "user.email=gate@example.com",
        "-c",
        "user.name=gate",
        "commit",
        "--allow-empty",
        "-qm",
        message,
    )


class TestEndToEnd:
    """Real-git cases: two commits, second carries the measured change."""

    def _repo(self, tmp_path: Path, second_files: int, message: str = "change") -> Path:
        repo = tmp_path / "repo"
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        (repo / "a.txt").write_text("x\n", encoding="utf-8")
        _commit(repo, "base")
        for i in range(second_files):
            (repo / f"f{i}.txt").write_text("x\n", encoding="utf-8")
        _commit(repo, message)
        return repo

    def test_small_diff_passes(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path, 1)
        assert gate.main(["--base", "HEAD~1"], cwd=repo) == 0

    def test_over_fail_fails(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path, 5)
        assert gate.main(["--base", "HEAD~1", "--fail", "3"], cwd=repo) == 1

    def test_marker_suppresses_e2e(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path, 5, "large-change: approved")
        assert gate.main(["--base", "HEAD~1", "--fail", "3"], cwd=repo) == 0

    def test_missing_base_skips_e2e(self, tmp_path: Path) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        (repo / "a.txt").write_text("x\n", encoding="utf-8")
        _commit(repo, "only")
        assert gate.main([], cwd=repo) == 0

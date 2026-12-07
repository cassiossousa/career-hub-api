"""Tests for scripts/check_no_force_push_main.py (pre-push force-push guard)."""

from __future__ import annotations

import runpy
import subprocess
from pathlib import Path
from typing import Protocol

import pytest

from scripts import check_no_force_push_main as guard

_REMOTE_SHA = "a" * 40
_LOCAL_SHA = "b" * 40
_SCRIPT_PATH = Path(guard.__file__)


def _completed(rc: int, out: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["git"], rc, stdout=out, stderr="")


class _GitRunner(Protocol):
    def __call__(self, *args: str) -> subprocess.CompletedProcess[str]: ...


def _fake_git(proc: subprocess.CompletedProcess[str]) -> _GitRunner:
    def fake(*args: str) -> subprocess.CompletedProcess[str]:
        return proc

    return fake


def _set_push_env(
    monkeypatch: pytest.MonkeyPatch,
    *,
    remote_branch: str = "refs/heads/main",
    remote_name: str = "origin",
    to_ref: str = _LOCAL_SHA,
) -> None:
    monkeypatch.setenv("PRE_COMMIT_REMOTE_BRANCH", remote_branch)
    monkeypatch.setenv("PRE_COMMIT_REMOTE_NAME", remote_name)
    monkeypatch.setenv("PRE_COMMIT_TO_REF", to_ref)


def _stub_lookups(
    monkeypatch: pytest.MonkeyPatch,
    *,
    tip: str | None,
    fast_forward: bool,
) -> None:
    def fake_remote_sha(remote_name: str, remote_branch: str) -> str | None:
        return tip

    def fake_is_fast_forward(remote_tip: str, local_sha: str) -> bool:
        return fast_forward

    monkeypatch.setattr(guard, "remote_sha", fake_remote_sha)
    monkeypatch.setattr(guard, "is_fast_forward", fake_is_fast_forward)


class TestGitHelpers:
    def test_git_runs_real_git(self) -> None:
        proc = guard.run_git("rev-parse", "--verify", "HEAD")
        assert proc.returncode == 0
        assert len(proc.stdout.strip()) == 40

    def test_remote_sha_parses_ls_remote(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(guard, "run_git", _fake_git(_completed(0, "abc123\trefs/heads/main\n")))
        assert guard.remote_sha("origin", "refs/heads/main") == "abc123"

    def test_remote_sha_empty_when_ref_absent(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(guard, "run_git", _fake_git(_completed(0, "")))
        assert guard.remote_sha("origin", "refs/heads/main") == ""

    def test_remote_sha_none_on_lookup_failure(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(guard, "run_git", _fake_git(_completed(128)))
        assert guard.remote_sha("origin", "refs/heads/main") is None

    def test_is_fast_forward_true(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(guard, "run_git", _fake_git(_completed(0)))
        assert guard.is_fast_forward(_REMOTE_SHA, _LOCAL_SHA) is True

    def test_is_fast_forward_false(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(guard, "run_git", _fake_git(_completed(1)))
        assert guard.is_fast_forward(_REMOTE_SHA, _LOCAL_SHA) is False


class TestMain:
    def test_no_pre_commit_env_is_noop(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("PRE_COMMIT_REMOTE_BRANCH", raising=False)
        monkeypatch.delenv("PRE_COMMIT_TO_REF", raising=False)
        assert guard.main() == 0

    def test_non_main_remote_branch_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _set_push_env(monkeypatch, remote_branch="refs/heads/feature-x")

        def boom(*args: str) -> str | None:
            raise AssertionError("git lookup must not run for non-main pushes")

        monkeypatch.setattr(guard, "remote_sha", boom)
        assert guard.main() == 0

    def test_main_branch_creation_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _set_push_env(monkeypatch)
        _stub_lookups(monkeypatch, tip="", fast_forward=False)
        assert guard.main() == 0

    def test_fast_forward_push_to_main_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _set_push_env(monkeypatch)
        _stub_lookups(monkeypatch, tip=_REMOTE_SHA, fast_forward=True)
        assert guard.main() == 0

    def test_non_fast_forward_push_to_main_fails(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _set_push_env(monkeypatch)
        _stub_lookups(monkeypatch, tip=_REMOTE_SHA, fast_forward=False)
        assert guard.main() == 1
        out = capsys.readouterr().out
        assert "non-fast-forward" in out
        assert _REMOTE_SHA in out
        assert _LOCAL_SHA in out

    def test_ls_remote_failure_warns_and_passes(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _set_push_env(monkeypatch)
        _stub_lookups(monkeypatch, tip=None, fast_forward=False)
        assert guard.main() == 0
        assert "WARN" in capsys.readouterr().out

    def test_branch_deletion_line_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _set_push_env(monkeypatch, to_ref="0" * 40)

        def boom(*args: str) -> str | None:
            raise AssertionError("deletion pushes must not reach the git lookup")

        monkeypatch.setattr(guard, "remote_sha", boom)
        assert guard.main() == 0

    def test_module_main_guard_exits_clean_off_main(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PRE_COMMIT_REMOTE_BRANCH", "refs/heads/feature-x")
        monkeypatch.delenv("PRE_COMMIT_TO_REF", raising=False)
        with pytest.raises(SystemExit) as excinfo:
            runpy.run_path(str(_SCRIPT_PATH), run_name="__main__")
        assert excinfo.value.code == 0

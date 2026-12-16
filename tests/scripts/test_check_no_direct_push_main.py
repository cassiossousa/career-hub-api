"""Tests for scripts/check_no_direct_push_main.py (pre-push PR-only guard)."""

from __future__ import annotations

import runpy
from pathlib import Path

import pytest

from scripts import check_no_direct_push_main as guard

_LOCAL_SHA = "b" * 40
_SCRIPT_PATH = Path(guard.__file__)


def _set_push_env(
    monkeypatch: pytest.MonkeyPatch,
    *,
    remote_branch: str = "refs/heads/main",
    to_ref: str = _LOCAL_SHA,
) -> None:
    monkeypatch.setenv("PRE_COMMIT_REMOTE_BRANCH", remote_branch)
    monkeypatch.setenv("PRE_COMMIT_TO_REF", to_ref)


class TestTargetsMain:
    def test_main_ref_with_committargets_main(self) -> None:
        assert guard.targets_main("refs/heads/main", _LOCAL_SHA) is True
        assert guard.targets_main("main", _LOCAL_SHA) is True

    def test_feature_branch_does_not_target_main(self) -> None:
        assert guard.targets_main("refs/heads/feature-x", _LOCAL_SHA) is False

    def test_deletion_line_does_not_target_main(self) -> None:
        assert guard.targets_main("refs/heads/main", "0" * 40) is False

    def test_empty_to_ref_does_not_target_main(self) -> None:
        assert guard.targets_main("refs/heads/main", "") is False


class TestMain:
    def test_no_pre_commit_env_is_noop(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("PRE_COMMIT_REMOTE_BRANCH", raising=False)
        monkeypatch.delenv("PRE_COMMIT_TO_REF", raising=False)
        assert guard.main() == 0

    def test_non_main_remote_branch_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _set_push_env(monkeypatch, remote_branch="refs/heads/feature-x")
        assert guard.main() == 0

    def test_fast_forward_push_to_main_fails(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _set_push_env(monkeypatch)
        assert guard.main() == 1
        out = capsys.readouterr().out
        assert "pull request" in out
        assert _LOCAL_SHA in out

    def test_branch_deletion_line_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _set_push_env(monkeypatch, to_ref="0" * 40)
        assert guard.main() == 0

    def test_module_main_guard_exits_nonzero_on_main(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _set_push_env(monkeypatch)
        with pytest.raises(SystemExit) as excinfo:
            runpy.run_path(str(_SCRIPT_PATH), run_name="__main__")
        assert excinfo.value.code == 1

    def test_module_main_guard_exits_clean_off_main(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PRE_COMMIT_REMOTE_BRANCH", "refs/heads/feature-x")
        monkeypatch.delenv("PRE_COMMIT_TO_REF", raising=False)
        with pytest.raises(SystemExit) as excinfo:
            runpy.run_path(str(_SCRIPT_PATH), run_name="__main__")
        assert excinfo.value.code == 0


def test_module_docstring_names_repo() -> None:
    assert guard.__doc__ is not None
    assert "career-hub-api" in guard.__doc__

"""Tests for scripts/guard_hook.py — PreToolUse policy hook.

Run with ``pytest tests/scripts/test_guard_hook.py``. Each case feeds a
PreToolUse payload through ``main()``'s stdin and asserts on the decision
JSON / silent allow, in-process (no subprocess needed).
"""

from __future__ import annotations

import io
import json
import sys

import pytest

from scripts import guard_hook


def run_hook(
    payload: dict[str, object] | str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, str]:
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    monkeypatch.setattr(sys, "stdin", io.StringIO(raw))
    with pytest.raises(SystemExit) as excinfo:
        guard_hook.main()
    exit_code = excinfo.value.code
    assert isinstance(exit_code, int)
    return exit_code, capsys.readouterr().out


def expect_block(out: str, pattern: str) -> None:
    decision = json.loads(out.split("\n")[0])
    assert decision["decision"] == "block"
    assert pattern in decision["reason"]


def payload(tool_name: str, tool_input: dict[str, object]) -> dict[str, object]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input,
    }


class TestFileTools:
    def test_blocks_write_to_env(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out = run_hook(payload("write", {"file_path": "/repo/.env"}), monkeypatch, capsys)
        assert code == 0
        expect_block(out, "secret env file")

    def test_blocks_nested_env_local(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out = run_hook(
            payload("edit", {"file_path": "apps/x/.env.local"}), monkeypatch, capsys
        )
        assert code == 0
        expect_block(out, "secret env file")

    def test_blocks_apply_patch_env_production(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        patch = (
            "*** Begin Patch\n*** Update File: config/.env.production\n@@\n-x\n+y\n*** End Patch"
        )
        code, out = run_hook(payload("apply_patch", {"patch": patch}), monkeypatch, capsys)
        assert code == 0
        expect_block(out, "secret env")

    def test_allows_env_example(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out = run_hook(payload("write", {"file_path": ".env.example"}), monkeypatch, capsys)
        assert code == 0
        assert out == ""

    def test_allows_source_file(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out = run_hook(payload("write", {"file_path": "src/app.py"}), monkeypatch, capsys)
        assert code == 0
        assert out == ""


class TestExecEnvWrites:
    def test_blocks_redirect_into_env(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out = run_hook(payload("exec", {"command": "echo KEY=1 > .env"}), monkeypatch, capsys)
        assert code == 0
        expect_block(out, "shell write to secret env file")

    def test_blocks_tee_env_local(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out = run_hook(
            payload("exec", {"command": "cat x | tee .env.local"}), monkeypatch, capsys
        )
        assert code == 0
        expect_block(out, "shell write to secret env file")

    def test_allows_reading_env_example(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out = run_hook(payload("exec", {"command": "cat .env.example"}), monkeypatch, capsys)
        assert code == 0
        assert out == ""


class TestExecGit:
    @pytest.mark.parametrize(
        ("command", "pattern"),
        [
            ("git push --force origin main", "force-push to main/master"),
            ("git push --force-with-lease origin master", "force-push"),
            ("git reset --hard HEAD~1", "reset --hard"),
            ("git clean -fd", "git clean"),
            ("git checkout -- src/", "checkout"),
            ("git restore src/app.py", "git restore"),
        ],
    )
    def test_blocks_destructive_git(
        self,
        command: str,
        pattern: str,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code, out = run_hook(payload("exec", {"command": command}), monkeypatch, capsys)
        assert code == 0
        expect_block(out, pattern)

    @pytest.mark.parametrize(
        "command",
        [
            "git push --force-with-lease origin feat/x",
            "git push origin main",
            "git restore --staged .",
        ],
    )
    def test_allows_safe_git(
        self,
        command: str,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code, out = run_hook(payload("exec", {"command": command}), monkeypatch, capsys)
        assert code == 0
        assert out == ""


class TestRobustness:
    def test_malformed_stdin_exits_0(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out = run_hook("not json", monkeypatch, capsys)
        assert code == 0
        assert out == ""

    def test_unrelated_tool_passes(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out = run_hook(payload("grep", {"pattern": "x"}), monkeypatch, capsys)
        assert code == 0
        assert out == ""

    def test_decide_unit(self) -> None:
        assert guard_hook.decide(payload("write", {"file_path": ".env"})) is not None
        assert guard_hook.decide(payload("exec", {"command": "ls"})) is None
        assert guard_hook.decide({}) is None


def test_module_docstring_names_repo() -> None:
    assert guard_hook.__doc__ is not None
    assert "career-hub-api" in guard_hook.__doc__

"""Tests for scripts/context_hook.py — subprocess-driven, like the node spec.

Each case builds a fixture project dir with .agents/context/ and drives the
hook with a stdin JSON payload, asserting on stdout/exit code/filesystem.
PostToolUse/Stop coverage lives in test_context_hook_stop.py.
"""

from __future__ import annotations

import ast
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import context_hook as context_hook_lib
from scripts.context_hook import _as_payload, _clean_and_pushed, _tool_file_path
from tests.scripts.context_hook_helpers import (
    SCRIPT,
    make_project,
    parse_stdout,
    run_hook,
    runtime_flag,
)


def test_no_ops_silently_outside_a_context_project(tmp_path: Path) -> None:
    project = make_project(tmp_path, with_context=False)
    result = run_hook(project, {"hook_event_name": "SessionStart", "session_id": "s1"})
    assert result.returncode == 0
    assert result.stdout.strip() == ""


def test_session_start_injects_index_and_freshness_rows(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    result = run_hook(project, {"hook_event_name": "SessionStart", "session_id": "s1"})
    assert result.returncode == 0
    out = parse_stdout(result.stdout)
    assert out is not None
    specific = out["hookSpecificOutput"]
    assert isinstance(specific, dict)
    assert specific["hookEventName"] == "SessionStart"
    ctx = specific["additionalContext"]
    assert isinstance(ctx, str)
    assert "Agent context" in ctx
    assert "jobs.md" in ctx
    # fixture dir is not a git repo -> no crash, no behind-count
    assert "NaN" not in ctx


def test_post_compaction_reinjects_with_its_own_event_name(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    result = run_hook(project, {"hook_event_name": "PostCompaction", "session_id": "s1"})
    out = parse_stdout(result.stdout)
    assert out is not None
    specific = out["hookSpecificOutput"]
    assert isinstance(specific, dict)
    assert specific["hookEventName"] == "PostCompaction"


def test_user_prompt_submit_is_retired(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    # The per-prompt staleness nag was removed (2026-12): the Stop hook owns
    # the end-of-change scout nudge. The event must stay silent even if a
    # global dispatcher still routes it here.
    result = run_hook(project, {"hook_event_name": "UserPromptSubmit", "prompt": "hello"})
    assert result.stdout.strip() == ""


def test_session_end_clears_runtime_state(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    run_hook(
        project,
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "edit",
            "tool_input": {"file_path": str(project / "src" / "foo.py")},
        },
    )
    assert runtime_flag(project).exists()
    run_hook(project, {"hook_event_name": "SessionEnd", "session_id": "s1"})
    assert not (project / ".agents" / "context" / ".runtime").exists()


def test_defers_to_global_hook_when_unset_and_global_config_exists(
    tmp_path: Path,
) -> None:
    project = make_project(tmp_path)
    # Simulate "global installed": point APPDATA at a fixture config containing
    # the context-hook marker, and do NOT set DEVIN_CONTEXT_HOOK.
    fake_appdata = tmp_path / "appdata"
    (fake_appdata / "devin").mkdir(parents=True)
    (fake_appdata / "devin" / "config.json").write_text(
        json.dumps({"hooks": {"Stop": [{"command": "python context-hook.py"}]}}),
        encoding="utf-8",
    )
    result = run_hook(
        project,
        {"hook_event_name": "SessionStart", "session_id": "s1"},
        extra_env={"APPDATA": str(fake_appdata)},
        drop_env=("DEVIN_CONTEXT_HOOK",),
    )
    assert result.returncode == 0
    # With a global config containing 'context-hook' and no global env flag,
    # the repo copy must stay silent.
    assert result.stdout.strip() == ""


def testinside_project_scopes_the_scout_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "proj"
    monkeypatch.setattr(context_hook_lib, "project_dir", project)
    inside = str(project / "src" / "foo.py")
    outside = str(tmp_path / "sibling" / "foo.py")
    assert context_hook_lib.inside_project(inside)
    assert context_hook_lib.inside_project("")
    assert context_hook_lib.inside_project("src/foo.py")
    assert not context_hook_lib.inside_project(outside)


def testinside_project_posix_branch(monkeypatch: pytest.MonkeyPatch) -> None:
    # Path's flavour follows os.name at call time, so patch it before building paths.
    monkeypatch.setattr(os, "name", "posix")
    project = Path("/opt/proj")
    monkeypatch.setattr(context_hook_lib, "project_dir", project)
    assert context_hook_lib.inside_project("/opt/proj/a.py")
    assert not context_hook_lib.inside_project("/opt/other.py")


def testinside_project_nt_branch(monkeypatch: pytest.MonkeyPatch) -> None:
    # Path's flavour follows os.name at call time and WindowsPath cannot be
    # instantiated off-Windows, so stub Path with posix-absolute semantics.
    class _PosixAbsolutePath:
        def __init__(self, value: str) -> None:
            self._value = value

        def is_absolute(self) -> bool:
            return self._value.startswith("/")

    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(context_hook_lib, "Path", _PosixAbsolutePath)
    monkeypatch.setattr(context_hook_lib, "project_dir", "/opt/proj")
    assert context_hook_lib.inside_project("/opt/proj/a.py")
    assert not context_hook_lib.inside_project("/opt/other.py")


def test_handle_post_tool_use_arms_flag_only_for_project_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "proj"
    runtime = project / ".agents" / "context" / ".runtime"
    flag = runtime / "unsurveyed-edits"
    monkeypatch.setattr(context_hook_lib, "project_dir", project)
    monkeypatch.setattr(context_hook_lib, "runtime_dir", runtime)
    monkeypatch.setattr(context_hook_lib, "flag_file", flag)

    def payload(file_path: str) -> dict[str, object]:
        return {
            "hook_event_name": "PostToolUse",
            "tool_name": "edit",
            "tool_input": {"file_path": file_path},
        }

    context_hook_lib.handle_post_tool_use(payload(str(project / "a.py")))
    assert flag.exists()
    flag.unlink()
    context_hook_lib.handle_post_tool_use(payload(str(tmp_path / "sibling" / "b.py")))
    assert not flag.exists()
    context_hook_lib.handle_post_tool_use(payload(str(project / ".agents" / "context" / "jobs.md")))
    assert not flag.exists()


def test_unknown_event_is_silent(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    result = run_hook(project, {"hook_event_name": "BogusEvent", "session_id": "s1"})
    assert result.returncode == 0
    assert result.stdout.strip() == ""


@pytest.fixture(autouse=True)
def _script_exists() -> None:
    assert SCRIPT.is_file()


class TestEmitAndGit:
    def test_emit_writes_json_line(self, capsys: pytest.CaptureFixture[str]) -> None:
        context_hook_lib.emit({"a": 1})
        assert json.loads(capsys.readouterr().out.strip()) == {"a": 1}

    def test_git_returns_stdout_on_success(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **k: subprocess.CompletedProcess([], 0, "  abc123\n", ""),
        )
        monkeypatch.setattr(context_hook_lib, "project_dir", tmp_path)
        assert context_hook_lib.git(["rev-parse", "HEAD"]) == "abc123"

    def test_git_returns_none_on_failure_and_oserror(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(context_hook_lib, "project_dir", tmp_path)
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **k: subprocess.CompletedProcess([], 128, "", "bad"),
        )
        assert context_hook_lib.git(["status"]) is None

        def boom(*a: object, **k: object) -> None:
            raise OSError("no git")

        monkeypatch.setattr(subprocess, "run", boom)
        assert context_hook_lib.git(["status"]) is None


class TestDeferToGlobal:
    def test_global_env_short_circuits(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("DEVIN_CONTEXT_HOOK", "global")
        assert context_hook_lib.defer_to_global() is False

    def test_config_mentioning_hook_defers(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.delenv("DEVIN_CONTEXT_HOOK", raising=False)
        cfg = tmp_path / "devin" / "config.json"
        cfg.parent.mkdir(parents=True)
        cfg.write_text('{"hooks": ["context-hook"]}', encoding="utf-8")
        monkeypatch.setenv("APPDATA", str(tmp_path))
        monkeypatch.setenv("USERPROFILE", str(tmp_path / "nope"))
        monkeypatch.setenv("HOME", str(tmp_path / "nope2"))
        assert context_hook_lib.defer_to_global() is True

    def test_missing_configs_do_not_defer(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.delenv("DEVIN_CONTEXT_HOOK", raising=False)
        monkeypatch.setenv("APPDATA", str(tmp_path / "missing"))
        monkeypatch.setenv("USERPROFILE", "")
        monkeypatch.setenv("HOME", "")
        assert context_hook_lib.defer_to_global() is False


class _Dirs:
    """Patches the hook's module-level paths at a tmp project tree."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        context = tmp_path / ".agents" / "context"
        context.mkdir(parents=True)
        self.context = context
        self.runtime = context / ".runtime"
        self.index = context / "index.md"
        self.flag = self.runtime / "unsurveyed-edits"
        monkeypatch.setattr(context_hook_lib, "context_dir", context)
        monkeypatch.setattr(context_hook_lib, "runtime_dir", self.runtime)
        monkeypatch.setattr(context_hook_lib, "index_file", self.index)
        monkeypatch.setattr(context_hook_lib, "flag_file", self.flag)
        monkeypatch.setattr(context_hook_lib, "project_dir", tmp_path)


class TestStalenessHelpers:
    def test_area_files_lists_only_md_except_index(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        dirs = _Dirs(monkeypatch, tmp_path)
        (dirs.context / "b.md").write_text("x", encoding="utf-8")
        (dirs.context / "a.md").write_text("x", encoding="utf-8")
        (dirs.context / "index.md").write_text("x", encoding="utf-8")
        (dirs.context / "notes.txt").write_text("x", encoding="utf-8")
        assert context_hook_lib.area_files() == ["a.md", "b.md"]

    def test_area_files_missing_dir_returns_empty(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(context_hook_lib, "context_dir", tmp_path / "nope")
        assert context_hook_lib.area_files() == []

    def test_last_reviewed_sha_parses_marker(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        dirs = _Dirs(monkeypatch, tmp_path)
        sha = "a" * 40
        (dirs.context / "jobs.md").write_text(f"last-reviewed: {sha}\n", encoding="utf-8")
        assert context_hook_lib.last_reviewed_sha("jobs.md") == sha
        (dirs.context / "jobs.md").write_text("no marker\n", encoding="utf-8")
        assert context_hook_lib.last_reviewed_sha("jobs.md") is None
        assert context_hook_lib.last_reviewed_sha("missing.md") is None

    def test_commits_behind_parses_and_handles_bad_output(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(context_hook_lib, "git", lambda *a, **k: "7")
        assert context_hook_lib.commits_behind("abc") == 7
        monkeypatch.setattr(context_hook_lib, "git", lambda *a, **k: None)
        assert context_hook_lib.commits_behind("abc") is None
        monkeypatch.setattr(context_hook_lib, "git", lambda *a, **k: "notanint")
        assert context_hook_lib.commits_behind("abc") is None

    def test_staleness_rows_cover_marker_states(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        dirs = _Dirs(monkeypatch, tmp_path)
        sha = "b" * 40
        (dirs.context / "marked.md").write_text(f"last-reviewed: {sha}\n", encoding="utf-8")
        (dirs.context / "unmarked.md").write_text("nothing\n", encoding="utf-8")

        def fake_git(args: list[str], **k: object) -> str | None:
            if args[0] == "rev-parse":
                return "headsha"
            return "3"

        monkeypatch.setattr(context_hook_lib, "git", fake_git)
        head, max_behind, rows = context_hook_lib.staleness()
        assert head == "headsha"
        assert max_behind == 3
        assert any("no last-reviewed marker" in r for r in rows)
        assert any("3 commit(s) behind" in r for r in rows)


class TestHandleInject:
    def test_emits_context_payload(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        dirs = _Dirs(monkeypatch, tmp_path)
        dirs.index.write_text("# Index\n", encoding="utf-8")
        (dirs.context / "a.md").write_text("x", encoding="utf-8")
        monkeypatch.setattr(context_hook_lib, "git", lambda *a, **k: "head")
        context_hook_lib.handle_inject("SessionStart")
        out = json.loads(capsys.readouterr().out.strip())
        specific = out["hookSpecificOutput"]
        assert specific["hookEventName"] == "SessionStart"
        assert "# Index" in specific["additionalContext"]
        assert "no last-reviewed marker" in specific["additionalContext"]

    def test_missing_index_is_silent(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _Dirs(monkeypatch, tmp_path)
        context_hook_lib.handle_inject("SessionStart")
        assert capsys.readouterr().out == ""

    def test_inject_reports_commits_behind(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        dirs = _Dirs(monkeypatch, tmp_path)
        dirs.index.write_text("# Index\n", encoding="utf-8")
        monkeypatch.setattr(context_hook_lib, "staleness", lambda: ("head", 3, ["- `a.md` — row"]))
        context_hook_lib.handle_inject("SessionStart")
        assert "3 commit(s) behind" in capsys.readouterr().out


class TestToolFilePath:
    def test_extracts_and_normalizes(self) -> None:
        assert _tool_file_path({"tool_input": {"file_path": "C:\\x\\y.py"}}) == "C:/x/y.py"
        assert _tool_file_path({"tool_input": {"path": "a/b.py"}}) == "a/b.py"
        assert _tool_file_path({"tool_input": "nope"}) == ""
        assert _tool_file_path({}) == ""


class TestHandlePostToolUse:
    def test_write_tool_arms_flag(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        dirs = _Dirs(monkeypatch, tmp_path)
        context_hook_lib.handle_post_tool_use(
            {"tool_name": "edit", "tool_input": {"file_path": str(tmp_path / "a.py")}}
        )
        assert dirs.flag.read_text() == "1\n"

    def test_non_write_tool_and_context_paths_skip(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        dirs = _Dirs(monkeypatch, tmp_path)
        context_hook_lib.handle_post_tool_use(
            {"tool_name": "read", "tool_input": {"file_path": str(tmp_path / "a.py")}}
        )
        context_hook_lib.handle_post_tool_use(
            {
                "tool_name": "edit",
                "tool_input": {"file_path": str(tmp_path / ".agents/context/x.md")},
            }
        )
        assert not dirs.flag.exists()

    def test_outside_project_and_write_failure(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        dirs = _Dirs(monkeypatch, tmp_path)
        sibling = tmp_path.parent / f"{tmp_path.name}-sibling"
        sibling.mkdir(exist_ok=True)
        context_hook_lib.handle_post_tool_use(
            {"tool_name": "write", "tool_input": {"file_path": str(sibling / "x.py")}}
        )
        assert not dirs.flag.exists()

        class DenyWrite:
            def write_text(self, *a: object, **k: object) -> int:
                raise OSError("denied")

        monkeypatch.setattr(context_hook_lib, "flag_file", DenyWrite())
        context_hook_lib.handle_post_tool_use(
            {"tool_name": "edit", "tool_input": {"file_path": str(tmp_path / "a.py")}}
        )


class TestCleanAndPushed:
    def test_states(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # dirty tree -> False
        monkeypatch.setattr(context_hook_lib, "git", lambda *a, **k: " M f.py")
        assert _clean_and_pushed() is False
        # git failure -> False
        monkeypatch.setattr(context_hook_lib, "git", lambda *a, **k: None)
        assert _clean_and_pushed() is False
        # clean but unpushed commits -> False
        monkeypatch.setattr(
            context_hook_lib,
            "git",
            lambda args, **k: "" if args[0] == "status" else "2",
        )
        assert _clean_and_pushed() is False
        # clean and fully pushed -> True
        monkeypatch.setattr(
            context_hook_lib,
            "git",
            lambda args, **k: "" if args[0] == "status" else "0",
        )
        assert _clean_and_pushed() is True


class TestHandleStop:
    def test_stop_hook_active_and_missing_flag_silent(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        dirs = _Dirs(monkeypatch, tmp_path)
        context_hook_lib.handle_stop({"stop_hook_active": True})
        context_hook_lib.handle_stop({"prompt_id": "p1"})
        assert capsys.readouterr().out == ""
        assert not dirs.flag.exists()

    def test_not_clean_and_pushed_stays_silent(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        dirs = _Dirs(monkeypatch, tmp_path)
        dirs.flag.parent.mkdir(parents=True, exist_ok=True)
        dirs.flag.write_text("1\n", encoding="utf-8")
        monkeypatch.setattr(context_hook_lib, "_clean_and_pushed", lambda: False)
        context_hook_lib.handle_stop({"prompt_id": "p1"})
        assert capsys.readouterr().out == ""

    def test_clean_pushed_emits_block_once(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        dirs = _Dirs(monkeypatch, tmp_path)
        dirs.flag.parent.mkdir(parents=True, exist_ok=True)
        dirs.flag.write_text("1\n", encoding="utf-8")
        monkeypatch.setattr(context_hook_lib, "_clean_and_pushed", lambda: True)
        context_hook_lib.handle_stop({"prompt_id": "p/1:x"})
        out = json.loads(capsys.readouterr().out.strip())
        assert out["decision"] == "block"
        assert "context" in out["reason"]
        # Second stop for the same prompt is deduped by the blocked- marker.
        context_hook_lib.handle_stop({"prompt_id": "p/1:x"})
        assert capsys.readouterr().out == ""
        assert (dirs.runtime / "blocked-p_1_x").exists()


class TestSessionEndAndPayload:
    def test_session_end_removes_runtime(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        dirs = _Dirs(monkeypatch, tmp_path)
        dirs.runtime.mkdir(parents=True)
        (dirs.runtime / "x").write_text("1", encoding="utf-8")
        context_hook_lib.handle_session_end()
        assert not dirs.runtime.exists()

    def test_as_payload_validates(self) -> None:
        assert _as_payload('{"a": 1}') == {"a": 1}
        with pytest.raises(SystemExit):
            _as_payload("not json")
        with pytest.raises(SystemExit):
            _as_payload("[1, 2]")


class _Stdin:
    def __init__(self, text: str) -> None:
        self._text = text

    def read(self) -> str:
        return self._text


class TestMain:
    def _run_main(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        payload: str,
        *,
        with_context: bool = True,
    ) -> None:
        context = tmp_path / ".agents" / "context"
        if with_context:
            context.mkdir(parents=True)
        monkeypatch.setattr(context_hook_lib, "context_dir", context)
        monkeypatch.setattr(context_hook_lib, "project_dir", tmp_path)
        monkeypatch.setattr(sys, "stdin", _Stdin(payload))
        with pytest.raises(SystemExit):
            context_hook_lib.main()

    def test_missing_context_dir_bails(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        self._run_main(monkeypatch, tmp_path, "{}", with_context=False)

    def test_unknown_event_is_silent(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self._run_main(monkeypatch, tmp_path, json.dumps({"hook_event_name": "Bogus"}))
        assert capsys.readouterr().out == ""


class TestMainEntryPoint:
    def test_unexpected_error_is_swallowed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # The __main__ guard must exit 0 even when main() raises — hooks can
        # never break a session.
        class _BadStdin:
            def read(self) -> str:
                raise RuntimeError("boom")

        monkeypatch.setattr(sys, "stdin", _BadStdin())
        with pytest.raises(SystemExit) as exc_info:
            runpy.run_module("scripts.context_hook", run_name="__main__")
        assert exc_info.value.code == 0


def test_module_docstring_names_repo() -> None:
    # context_hook.py runs main() on import (hook entrypoint), so read the
    # docstring from the AST instead of importing the module.
    doc = ast.get_docstring(ast.parse(SCRIPT.read_text(encoding="utf-8")))
    assert doc is not None
    assert "career-hub-api" in doc

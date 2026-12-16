"""Tests for scripts/context_hook.py — subprocess-driven, like the node spec.

Each case builds a fixture project dir with .agents/context/ and drives the
hook with a stdin JSON payload, asserting on stdout/exit code/filesystem.
PostToolUse/Stop coverage lives in test_context_hook_stop.py.
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path

import pytest

from scripts import context_hook_lib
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


def test_module_docstring_names_repo() -> None:
    # context_hook.py runs main() on import (hook entrypoint), so read the
    # docstring from the AST instead of importing the module.
    doc = ast.get_docstring(ast.parse(SCRIPT.read_text(encoding="utf-8")))
    assert doc is not None
    assert "career-hub-api" in doc

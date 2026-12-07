"""context_hook PostToolUse/Stop tests — runtime flag and block-once nudge."""

from __future__ import annotations

from pathlib import Path

from tests.scripts.context_hook_helpers import (
    _git,
    make_git_project,
    make_project,
    parse_stdout,
    run_hook,
    runtime_flag,
)


def test_post_tool_use_flags_writes_outside_agents_context_only(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    inside = run_hook(
        project,
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "edit",
            "tool_input": {"file_path": str(project / ".agents" / "context" / "jobs.md")},
        },
    )
    assert inside.stdout.strip() == ""
    assert not runtime_flag(project).exists()

    outside = run_hook(
        project,
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "write",
            "tool_input": {"file_path": str(project / "src" / "foo.py")},
        },
    )
    assert outside.returncode == 0
    assert runtime_flag(project).exists()

    read_only = run_hook(
        project,
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "read",
            "tool_input": {"file_path": str(project / "src" / "foo.py")},
        },
    )
    assert read_only.stdout.strip() == ""


def _flag_unsurveyed_edit(project: Path) -> None:
    run_hook(
        project,
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "edit",
            "tool_input": {"file_path": str(project / "src" / "foo.py")},
        },
    )


def _stop(project: Path, prompt_id: str, *, active: bool = False) -> str:
    result = run_hook(
        project,
        {
            "hook_event_name": "Stop",
            "session_id": "s1",
            "prompt_id": prompt_id,
            "stop_hook_active": active,
        },
    )
    return result.stdout


def test_stop_blocks_once_per_prompt_when_flag_is_set_and_work_is_pushed(
    tmp_path: Path,
) -> None:
    project = make_git_project(tmp_path)
    _flag_unsurveyed_edit(project)

    first = _stop(project, "p1")
    out = parse_stdout(first)
    assert out is not None
    assert out["decision"] == "block"
    assert "api-context-scout" in str(out["reason"])

    # second stop attempt for the same prompt is allowed through
    assert _stop(project, "p1").strip() == ""

    # a new prompt gets nudged again while the flag persists
    out3 = parse_stdout(_stop(project, "p2"))
    assert out3 is not None
    assert out3["decision"] == "block"

    # stop_hook_active always allows
    assert _stop(project, "p3", active=True).strip() == ""


def test_stop_stays_silent_until_changes_are_committed_and_pushed(tmp_path: Path) -> None:
    project = make_git_project(tmp_path)
    _flag_unsurveyed_edit(project)

    # uncommitted change -> silent, and the once-per-prompt marker stays free
    (project / "src").mkdir()
    (project / "src" / "foo.py").write_text("x = 1\n", encoding="utf-8")
    assert _stop(project, "p1").strip() == ""

    # committed but unpushed -> still silent
    _git(project, "add", "-A")
    _git(project, "commit", "-m", "work")
    assert _stop(project, "p2").strip() == ""

    # pushed -> the very end: nudge fires. p1 was attempted while dirty, so
    # its once-per-prompt marker was never consumed and it blocks now.
    _git(project, "push")
    out = parse_stdout(_stop(project, "p1"))
    assert out is not None
    assert out["decision"] == "block"
    assert "api-context-scout" in str(out["reason"])


def test_stop_is_silent_without_the_unsurveyed_edits_flag(tmp_path: Path) -> None:
    project = make_git_project(tmp_path)
    result = run_hook(
        project,
        {
            "hook_event_name": "Stop",
            "session_id": "s1",
            "prompt_id": "p1",
            "stop_hook_active": False,
        },
    )
    assert result.stdout.strip() == ""

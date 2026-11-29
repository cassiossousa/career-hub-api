"""context_hook PostToolUse/Stop tests — runtime flag and block-once nudge."""

from __future__ import annotations

from pathlib import Path

from tests.scripts.context_hook_helpers import (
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


def test_stop_blocks_once_per_prompt_when_flag_is_set(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    run_hook(
        project,
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "edit",
            "tool_input": {"file_path": str(project / "src" / "foo.py")},
        },
    )
    first = run_hook(
        project,
        {
            "hook_event_name": "Stop",
            "session_id": "s1",
            "prompt_id": "p1",
            "stop_hook_active": False,
        },
    )
    out = parse_stdout(first.stdout)
    assert out is not None
    assert out["decision"] == "block"
    assert "context-scout" in str(out["reason"])

    # second stop attempt for the same prompt is allowed through
    second = run_hook(
        project,
        {
            "hook_event_name": "Stop",
            "session_id": "s1",
            "prompt_id": "p1",
            "stop_hook_active": False,
        },
    )
    assert second.stdout.strip() == ""

    # a new prompt gets nudged again while the flag persists
    third = run_hook(
        project,
        {
            "hook_event_name": "Stop",
            "session_id": "s1",
            "prompt_id": "p2",
            "stop_hook_active": False,
        },
    )
    out3 = parse_stdout(third.stdout)
    assert out3 is not None
    assert out3["decision"] == "block"

    # stop_hook_active always allows
    active = run_hook(
        project,
        {
            "hook_event_name": "Stop",
            "session_id": "s1",
            "prompt_id": "p3",
            "stop_hook_active": True,
        },
    )
    assert active.stdout.strip() == ""


def test_stop_is_silent_without_the_unsurveyed_edits_flag(tmp_path: Path) -> None:
    project = make_project(tmp_path)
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

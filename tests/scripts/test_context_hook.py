"""Tests for scripts/context_hook.py — subprocess-driven, like the node spec.

Each case builds a fixture project dir with .agents/context/ and drives the
hook with a stdin JSON payload, asserting on stdout/exit code/filesystem.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "context_hook.py"

INDEX_MD = "# Index\n\n| file | area |\n|---|---|\n| jobs.md | jobs |\n"
JOBS_MD = (
    "---\narea: jobs\nlast-reviewed: deadbeefdeadbeefdeadbeefdeadbeefdeadbeef\n---\n\n# Jobs\n"
)


def make_project(tmp_path: Path, *, with_context: bool = True, with_index: bool = True) -> Path:
    context = tmp_path / ".agents" / "context"
    if with_context:
        context.mkdir(parents=True)
        if with_index:
            (context / "index.md").write_text(INDEX_MD, encoding="utf-8")
            (context / "jobs.md").write_text(JOBS_MD, encoding="utf-8")
    return tmp_path


def run_hook(
    project: Path,
    payload: dict[str, object],
    *,
    extra_env: dict[str, str] | None = None,
    drop_env: tuple[str, ...] = (),
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["DEVIN_PROJECT_DIR"] = str(project)
    env["DEVIN_CONTEXT_HOOK"] = "global"
    env.update(extra_env or {})
    for key in drop_env:
        env.pop(key, None)
    return subprocess.run(  # noqa: S603 — fixed argv: sys.executable + script path
        [sys.executable, str(SCRIPT)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
    )


def parse_stdout(out: str) -> dict[str, object] | None:
    first = out.strip().splitlines()
    if not first:
        return None
    parsed: object = json.loads(first[0])
    if not isinstance(parsed, dict):
        return None
    return {str(key): value for key, value in parsed.items()}


def runtime_flag(project: Path) -> Path:
    return project / ".agents" / "context" / ".runtime" / "unsurveyed-edits"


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


def test_user_prompt_submit_silent_in_non_git_dir(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    # fixture dir is not a git repo -> staleness() finds no measurable
    # behind count -> silent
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


@pytest.fixture(autouse=True)
def _script_exists() -> None:
    assert SCRIPT.is_file()

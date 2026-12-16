#!/usr/bin/env python3
"""PreToolUse policy hook — job-tracker-api implementation.

Wired for ``write|edit|apply_patch|notebook_edit|exec`` in
``.devin/hooks.v1.json``. Blocks tool calls that would write secret env
files or run destructive/forbidden git operations. Port of career-hub's
``scripts/guard-hook.mjs``; keep behavior identical.

Contract: hooks must never break a session — any internal error exits 0
silently. A block is signalled by printing ``{"decision": "block",
"reason": ...}`` on stdout; allows print nothing.

Rules:
1. File writes to ``.env`` / ``.env.*`` are blocked, EXCEPT ``*.example``
   templates. Shell commands that redirect/copy into env paths likewise.
2. ``git push`` with a force flag targeting main/master is blocked;
   feature-branch force-push stays allowed.
3. Work-discarding git ops are blocked: ``git reset --hard``,
   ``git clean -f*``, ``git checkout --``, ``git restore`` without
   ``--staged``.
"""

from __future__ import annotations

import json
import re
import sys
from typing import NoReturn

FILE_TOOLS = frozenset({"write", "edit", "apply_patch", "notebook_edit"})

_ENV_PATH_RE = re.compile(r"(^|[/\\])\.env(\.[^/\\]*)?$")
_ENV_EXAMPLE_RE = re.compile(r"\.example$")
_PATCH_PATH_RE = re.compile(
    r"(?:\*\*\*\s+(?:Update|Add|Delete) File:\s*|diff --git\s+a/\S+\s+b/)(\S+)"
)
_WRITE_OP_RE = re.compile(r">>|>|\btee\b|\bcp\b|\bmv\b|\bsed\s+-i|\bdd\b")
_ENV_TOKEN_RE = re.compile(r"[\w./~\\-]*\.env[\w.-]*")
_GIT_PUSH_RE = re.compile(r"\bgit\b")
_PUSH_RE = re.compile(r"\bpush\b")
_FORCE_RES = (
    re.compile(r"--force(?:-with-lease|-if-includes)?\b"),
    re.compile(r"(?:^|\s)-f(?:\s|$)"),
)
_MAIN_TARGET_RES = (
    re.compile(r"(?:^|\s)(?:main|master)(?:\s|$)"),
    re.compile(r"HEAD:(?:main|master)\b"),
)
_DISCARD_RULES = (
    (
        re.compile(r"\bgit\s+reset\s+--hard\b"),
        "git reset --hard discards uncommitted work - blocked",
    ),
    (
        re.compile(r"\bgit\s+clean\b[^|;&]*-[a-zA-Z]*f"),
        "git clean -f deletes untracked files - blocked",
    ),
    (
        re.compile(r"\bgit\s+checkout\s+(?:--|\.)"),
        "git checkout --/. discards uncommitted changes - blocked",
    ),
)
_RESTORE_RE = re.compile(r"\bgit\s+restore\b")
_STAGED_ONLY_RE = re.compile(r"--staged\b")


def _is_secret_env_path(path_str: str) -> bool:
    normalized = path_str.replace("\\", "/")
    return bool(_ENV_PATH_RE.search(normalized)) and not _ENV_EXAMPLE_RE.search(normalized)


def _file_tool_paths(tool_input: dict[str, object]) -> list[str]:
    paths: list[str] = []
    for key in ("file_path", "notebook_path", "path"):
        value = tool_input.get(key)
        if isinstance(value, str):
            paths.append(value)
    for key in ("patch", "input", "command"):
        value = tool_input.get(key)
        if not isinstance(value, str):
            continue
        paths.extend(match.group(1) for match in _PATCH_PATH_RE.finditer(value))
    return paths


def _check_file_tool(tool_input: dict[str, object]) -> str | None:
    for path in _file_tool_paths(tool_input):
        if _is_secret_env_path(path):
            return (
                f'write to secret env file "{path}" is blocked '
                "(.env.example templates are allowed)"
            )
    return None


def _check_shell_env_write(command: str) -> str | None:
    # Shell writes into secret env files (echo x > .env, tee .env.local, ...).
    if not _WRITE_OP_RE.search(command):
        return None
    for token in _ENV_TOKEN_RE.findall(command):
        if _is_secret_env_path(token):
            return f'shell write to secret env file "{token}" is blocked'
    return None


def _is_force_push_to_main(command: str) -> bool:
    is_push = bool(_GIT_PUSH_RE.search(command) and _PUSH_RE.search(command))
    forced = any(rx.search(command) for rx in _FORCE_RES)
    on_main = any(rx.search(command) for rx in _MAIN_TARGET_RES)
    return is_push and forced and on_main


def _check_git_force_push(command: str) -> str | None:
    if not _is_force_push_to_main(command):
        return None
    return "git force-push to main/master is blocked (main only advances via merged PRs)"


def _check_git_work_discard(command: str) -> str | None:
    for rx, reason in _DISCARD_RULES:
        if rx.search(command):
            return reason
    # `git restore` without --staged discards worktree changes; --staged
    # only unstages and is safe.
    if _RESTORE_RE.search(command) and not _STAGED_ONLY_RE.search(command):
        return "git restore discards uncommitted changes - blocked (use --staged to unstage only)"
    return None


def _check_exec_command(command: str) -> str | None:
    return (
        _check_shell_env_write(command)
        or _check_git_force_push(command)
        or _check_git_work_discard(command)
    )


def decide(payload: dict[str, object]) -> str | None:
    """Return a block reason or None for a PreToolUse payload."""
    tool_name = payload.get("tool_name")
    tool_input = payload.get("tool_input")
    if not isinstance(tool_name, str) or not isinstance(tool_input, dict):
        return None
    if tool_name in FILE_TOOLS:
        return _check_file_tool(tool_input)
    if tool_name == "exec":
        command = tool_input.get("command")
        if isinstance(command, str):
            return _check_exec_command(command)
    return None


def _bail() -> NoReturn:
    sys.exit(0)


def main() -> None:
    try:
        raw = sys.stdin.read()
        payload: object = json.loads(raw)
    except (OSError, json.JSONDecodeError):
        _bail()
    if not isinstance(payload, dict):
        _bail()
    reason = decide(payload)
    if reason:
        print(json.dumps({"decision": "block", "reason": reason}))
    _bail()


if __name__ == "__main__":
    try:
        main()
    except Exception:  # hooks must never break a session
        _bail()

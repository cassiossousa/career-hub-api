#!/usr/bin/env python3
""".agents/context lifecycle hook — job-tracker-api implementation.

Wired for SessionStart, PostCompaction, PostToolUse, Stop, and SessionEnd:
PostToolUse only writes the unsurveyed-edits flag (silent), and the Stop
nudge fires solely once the tree is clean and fully pushed — the very end
of the work, never mid-task. UserPromptSubmit stays retired. Always exits
0; any internal failure is silent so hooks never break a session.

Stdlib only — this script runs inside agent hook shells where the project
environment (uv/venv) may not be active. Port of career-hub's
scripts/context-hook.mjs; keep behavior identical.

Handlers and git helpers live in ``scripts/context_hook_lib.py``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.context_hook_lib import (
    context_dir,
    defer_to_global,
    handle_inject,
    handle_post_tool_use,
    handle_session_end,
    handle_stop,
)


def bail() -> NoReturn:
    sys.exit(0)


def _as_payload(raw: str) -> dict[str, object]:
    try:
        parsed: object = json.loads(raw)
    except json.JSONDecodeError:
        bail()
    if not isinstance(parsed, dict):
        bail()
    return {str(key): value for key, value in parsed.items()}


def _dispatch(event_name: str, payload: dict[str, object]) -> None:
    if event_name in ("SessionStart", "PostCompaction"):
        handle_inject(event_name)
    elif event_name == "PostToolUse":
        handle_post_tool_use(payload)
    elif event_name == "Stop":
        handle_stop(payload)
    elif event_name == "SessionEnd":
        handle_session_end()


def main() -> None:
    try:
        raw = sys.stdin.read()
    except OSError:
        bail()
    payload = _as_payload(raw)
    event = payload.get("hook_event_name")
    event_name = event if isinstance(event, str) else ""
    if not context_dir.is_dir():
        bail()
    if defer_to_global():
        bail()
    _dispatch(event_name, payload)
    bail()


try:
    main()
except Exception:  # hooks must never break a session
    bail()

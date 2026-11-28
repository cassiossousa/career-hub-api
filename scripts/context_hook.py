#!/usr/bin/env python3
""".agents/context lifecycle hook — job-tracker-api implementation.

Handles SessionStart, PostCompaction, UserPromptSubmit, PostToolUse, Stop,
and SessionEnd for the scout-maintained project context store. Always exits
0; any internal failure is silent so hooks never break a session.

Stdlib only — this script runs inside agent hook shells where the project
environment (uv/venv) may not be active. Port of career-hub's
scripts/context-hook.mjs; keep behavior identical.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

WRITE_TOOLS = frozenset({"write", "edit", "apply_patch", "notebook_edit"})

_SHA_RE = re.compile(r"^last-reviewed:\s*([0-9a-f]{7,40})\s*$", re.IGNORECASE | re.MULTILINE)
_PROMPT_ID_RE = re.compile(r"[^a-zA-Z0-9_-]")

project_dir = Path(os.environ.get("DEVIN_PROJECT_DIR") or os.getcwd())
context_dir = project_dir / ".agents" / "context"
runtime_dir = context_dir / ".runtime"
index_file = context_dir / "index.md"
flag_file = runtime_dir / "unsurveyed-edits"


def emit(obj: dict[str, object]) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")


def bail() -> NoReturn:
    sys.exit(0)


def git(args: list[str]) -> str | None:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=project_dir,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


# When the global dispatcher (%APPDATA%/devin/config.json) already routes to
# this script, the per-repo .devin/hooks.v1.json copy must stay silent or the
# context would be injected twice. DEVIN_CONTEXT_HOOK=global marks dispatch.
def defer_to_global() -> bool:
    if os.environ.get("DEVIN_CONTEXT_HOOK") == "global":
        return False
    candidates: list[Path] = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append(Path(appdata) / "devin" / "config.json")
    userprofile = os.environ.get("USERPROFILE")
    if userprofile:
        candidates.append(Path(userprofile) / ".config" / "devin" / "config.json")
    home = os.environ.get("HOME")
    if home:
        candidates.append(Path(home) / ".config" / "devin" / "config.json")
    for path in candidates:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            if "context-hook" in text or "context_hook" in text:
                return True
        except OSError:
            # missing/unreadable config — keep checking
            continue
    return False


def area_files() -> list[str]:
    try:
        return sorted(
            f.name
            for f in context_dir.iterdir()
            if f.is_file() and f.suffix == ".md" and f.name != "index.md"
        )
    except OSError:
        return []


def last_reviewed_sha(name: str) -> str | None:
    try:
        head = (context_dir / name).read_text(encoding="utf-8", errors="replace")[:4000]
    except OSError:
        return None
    match = _SHA_RE.search(head)
    return match.group(1) if match else None


def commits_behind(sha: str) -> int | None:
    out = git(["rev-list", "--count", f"{sha}..HEAD"])
    if out is None:
        return None
    try:
        return int(out)
    except ValueError:
        return None


def staleness() -> tuple[str | None, int, list[str]]:
    head = git(["rev-parse", "HEAD"])
    rows: list[str] = []
    max_behind = 0
    for name in area_files():
        sha = last_reviewed_sha(name)
        if sha is None:
            rows.append(f"- `{name}` — no last-reviewed marker")
            continue
        behind = commits_behind(sha)
        if behind is not None:
            max_behind = max(max_behind, behind)
        suffix = "" if behind is None else f", {behind} commit(s) behind HEAD"
        rows.append(f"- `{name}` — reviewed at `{sha[:8]}`{suffix}")
    return head, max_behind, rows


def handle_inject(event: str) -> None:
    try:
        index = index_file.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return
    _head, max_behind, rows = staleness()
    freshness = "Freshness (HEAD vs last scout review"
    if max_behind > 0:
        freshness += f" — {max_behind} commit(s) behind"
    freshness += "):"
    context = "\n".join(
        [
            "## Agent context (auto-injected from .agents/context/)",
            "",
            index,
            "",
            freshness,
            *rows,
            "",
            (
                "Protocol: read the relevant area file under .agents/context/ "
                "before editing that area. The scout refreshes these files — "
                "run /context-scout after meaningful changes; the agent is "
                "nudged automatically at turn end."
            ),
        ]
    )
    emit({"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}})


def handle_prompt_submit() -> None:
    _head, max_behind, _rows = staleness()
    if max_behind <= 0:
        return
    emit(
        {
            "hookSpecificOutput": {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": (
                    f"Project context is ~{max_behind} commit(s) behind HEAD. "
                    "If this task changes architecture or product behavior, "
                    "run /context-scout when finished."
                ),
            }
        }
    )


def _tool_file_path(payload: dict[str, object]) -> str:
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return ""
    raw = tool_input.get("file_path") or tool_input.get("path") or ""
    return str(raw).replace("\\", "/")


def handle_post_tool_use(payload: dict[str, object]) -> None:
    tool_name = payload.get("tool_name")
    if not isinstance(tool_name, str) or tool_name not in WRITE_TOOLS:
        return
    if "/.agents/context/" in _tool_file_path(payload):
        return
    try:
        runtime_dir.mkdir(parents=True, exist_ok=True)
        flag_file.write_text("1\n", encoding="utf-8")
    except OSError:
        # runtime state is best-effort
        pass


def handle_stop(payload: dict[str, object]) -> None:
    if payload.get("stop_hook_active"):
        return
    if not flag_file.exists():
        return
    prompt_id = _PROMPT_ID_RE.sub("_", str(payload.get("prompt_id") or "unknown"))
    blocked_file = runtime_dir / f"blocked-{prompt_id}"
    try:
        runtime_dir.mkdir(parents=True, exist_ok=True)
        # Fail-if-exists: 'x' mode raises FileExistsError when already nudged.
        with blocked_file.open("x", encoding="utf-8") as fh:
            fh.write("1\n")
    except OSError:
        return  # already nudged for this prompt (or runtime unwritable)
    emit(
        {
            "decision": "block",
            "reason": (
                "Code changed this session but .agents/context/ has not been "
                "scouted. Invoke the /context-scout skill (runs the scout "
                "subagent) to refresh project context before stopping. If the "
                "changes are trivial, the scout may clear the flag without "
                "content edits."
            ),
        }
    )


def handle_session_end() -> None:
    # best-effort cleanup; ignore_errors covers missing/unwritable runtime dir
    shutil.rmtree(runtime_dir, ignore_errors=True)


def _as_payload(raw: str) -> dict[str, object]:
    try:
        parsed: object = json.loads(raw)
    except json.JSONDecodeError:
        bail()
    if not isinstance(parsed, dict):
        bail()
    return {str(key): value for key, value in parsed.items()}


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

    if event_name in ("SessionStart", "PostCompaction"):
        handle_inject(event_name)
    elif event_name == "UserPromptSubmit":
        handle_prompt_submit()
    elif event_name == "PostToolUse":
        handle_post_tool_use(payload)
    elif event_name == "Stop":
        handle_stop(payload)
    elif event_name == "SessionEnd":
        handle_session_end()
    bail()


try:
    main()
except Exception:  # hooks must never break a session
    bail()

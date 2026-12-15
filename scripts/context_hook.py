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
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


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


def git(args: list[str], *, cwd: Path | None = None) -> str | None:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd if cwd is not None else project_dir,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


# Stay silent when the global dispatcher already routes here
# (DEVIN_CONTEXT_HOOK=global), or context would be injected twice.
def _config_candidates() -> list[Path]:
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
    return candidates


def _mentions_context_hook(text: str) -> bool:
    return "context-hook" in text or "context_hook" in text


def defer_to_global() -> bool:
    if os.environ.get("DEVIN_CONTEXT_HOOK") == "global":
        return False
    for path in _config_candidates():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            # missing/unreadable config — keep checking
            continue
        if _mentions_context_hook(text):
            return True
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
                "run /api-context-scout after meaningful changes."
            ),
        ]
    )
    emit({"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}})


def _tool_file_path(payload: dict[str, object]) -> str:
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return ""
    raw = tool_input.get("file_path") or tool_input.get("path") or ""
    return str(raw).replace("\\", "/")


def inside_project(file_path: str) -> bool:
    """True when the file belongs to this repo; sibling-repo edits must not
    arm the scout flag. Unknown/relative paths count as local."""
    if not file_path:
        return True
    normalized = file_path.replace("\\", "/").rstrip("/")
    if not Path(normalized).is_absolute():
        return True
    root = str(project_dir).replace("\\", "/").rstrip("/")
    if os.name == "nt":
        return normalized.lower().startswith(f"{root.lower()}/")
    return normalized.startswith(f"{root}/")


def handle_post_tool_use(payload: dict[str, object]) -> None:
    tool_name = payload.get("tool_name")
    if not isinstance(tool_name, str) or tool_name not in WRITE_TOOLS:
        return
    file_path = _tool_file_path(payload)
    if "/.agents/context/" in file_path:
        return
    if not inside_project(file_path):
        return
    try:
        runtime_dir.mkdir(parents=True, exist_ok=True)
        flag_file.write_text("1\n", encoding="utf-8")
    except OSError:
        # runtime state is best-effort
        pass


def _clean_and_pushed() -> bool:
    """True only when the working tree is clean and HEAD has no unpushed commits."""
    status = git(["status", "--porcelain"])
    if status is None or status != "":
        return False
    return git(["rev-list", "--count", "@{u}..HEAD"]) == "0"


def handle_stop(payload: dict[str, object]) -> None:
    if payload.get("stop_hook_active"):
        return
    if not flag_file.exists():
        return
    # Nudge only once everything is committed and pushed; mid-task stops
    # stay silent and keep the once-per-prompt marker unconsumed.
    if not _clean_and_pushed():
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
                "scouted. Invoke the /api-context-scout skill (runs the scout "
                "subagent) to refresh project context before stopping. If the "
                "changes are trivial, the scout may clear the flag without "
                "content edits."
            ),
        }
    )


def handle_session_end() -> None:
    # best-effort cleanup; ignore_errors covers missing/unwritable runtime dir
    shutil.rmtree(runtime_dir, ignore_errors=True)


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


if __name__ == "__main__":
    try:
        main()
    except Exception:  # hooks must never break a session
        bail()

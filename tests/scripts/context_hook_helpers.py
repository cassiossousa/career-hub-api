"""Shared fixture builders for context_hook subprocess tests."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "context_hook.py"
GIT = shutil.which("git") or "git"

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


def _git(project: Path, *args: str) -> None:
    subprocess.run(  # noqa: S603 — fixed argv: resolved git + test-controlled args
        [GIT, *args],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )


def make_git_project(tmp_path: Path) -> Path:
    """Project inside a real git repo whose only commit is pushed to a local
    bare origin — the state the Stop nudge requires (clean tree, @{u}..HEAD == 0).
    The bare origin lives beside tmp_path so it never dirties the tree."""
    project = make_project(tmp_path)
    origin = tmp_path.parent / f"{tmp_path.name}-origin.git"
    subprocess.run(  # noqa: S603 — fixed argv: resolved git init --bare
        [GIT, "init", "--bare", str(origin)],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    (project / ".gitignore").write_text(".agents/context/.runtime/\n", encoding="utf-8")
    _git(project, "init", "-b", "main")
    _git(project, "config", "user.email", "test@example.com")
    _git(project, "config", "user.name", "Test")
    _git(project, "remote", "add", "origin", str(origin))
    _git(project, "add", "-A")
    _git(project, "commit", "-m", "init")
    _git(project, "push", "-u", "origin", "main")
    return project

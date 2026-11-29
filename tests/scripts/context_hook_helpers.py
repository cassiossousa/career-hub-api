"""Shared fixture builders for context_hook subprocess tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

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

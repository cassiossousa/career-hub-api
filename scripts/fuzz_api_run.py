#!/usr/bin/env python3
"""Subprocess and env helpers for ``scripts/fuzz_api.py``.

Kept separate so the CLI module stays under the module-length gate; every
function here is side-effecting (subprocess/env) and unit-tested via mocks.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_EXAMPLES = "60"


def run_schemathesis(base: str, api_key: str) -> int:
    schemathesis = shutil.which("schemathesis")
    if schemathesis is None:
        print("schemathesis CLI not found on PATH (it ships with the dev deps).", file=sys.stderr)
        return 2
    env = os.environ.copy()
    # Schemathesis prints a Unicode banner; Windows consoles default to cp1252.
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    args = [
        schemathesis,
        "run",
        f"{base}/openapi.json",
        "--checks",
        "all",
        "--max-examples",
        MAX_EXAMPLES,
        "--header",
        f"Authorization: Bearer {api_key}",
        "--report",
        "junit",
        "--report-junit-path",
        "schemathesis-junit.xml",
    ]
    seed = os.environ.get("SCHEMATHESIS_SEED")
    if seed:
        args += ["--seed", seed]
    return subprocess.run(args, cwd=ROOT, env=env).returncode


def fuzz_env(db_url: str, api_key: str) -> dict[str, str]:
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["API_KEY"] = api_key
    env["ENVIRONMENT"] = "test"
    env["ENABLE_DOCS"] = "true"
    # Fetchers must not hit live third-party boards: a single
    # POST /api/ingestion/runs can scrape for minutes, far beyond the
    # schemathesis request timeout. Disabled fetchers record honest
    # failed runs, so the endpoint contract is still fully exercised.
    env["INGESTION_LIVE_FETCH"] = "false"
    return env


def upgrade_db(env: dict[str, str]) -> int:
    upgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if upgrade.returncode != 0:
        print(upgrade.stdout + upgrade.stderr, file=sys.stderr)
    return upgrade.returncode

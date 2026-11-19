"""Shared primitives for the deep audit: HTTP, compose, health, reporting."""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "http://127.0.0.1:8000"
API_KEY = "audit-deep-smoke-key-0123456789abcdef012345"
HEALTH_TIMEOUT = 240


def http_request(
    method: str, path: str, *, headers: dict[str, str] | None = None, body: bytes | None = None
) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(  # noqa: S310 - localhost smoke target only
        BASE_URL + path, data=body, method=method, headers=headers or {}
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def compose_exec(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["API_KEY"] = API_KEY
    return subprocess.run(
        ["docker", "compose", "--env-file", ".env.example", "exec", "-T", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )


def compose(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    # Pin the smoke key so the API container and the audit client agree,
    # regardless of the developer's local .env.
    env["API_KEY"] = API_KEY
    return subprocess.run(
        ["docker", "compose", "--env-file", ".env.example", *args],
        cwd=ROOT,
        env=env,
        check=check,
        capture_output=True,
        text=True,
    )


def wait_for_health() -> bool:
    deadline = time.monotonic() + HEALTH_TIMEOUT
    while time.monotonic() < deadline:
        try:
            status, _, _ = http_request("GET", "/api/health")
            if status == 200:
                return True
        except OSError:
            pass
        time.sleep(3)
    return False


def check(name: str, ok: bool, detail: str = "") -> bool:
    print(f"  {'PASS' if ok else 'FAIL'} {name}" + (f" — {detail}" if detail else ""))
    return ok


def teardown() -> None:
    if os.environ.get("AUDIT_DEEP_KEEP_UP") == "1":
        print("== teardown skipped (AUDIT_DEEP_KEEP_UP=1) ==")
        return
    print("== teardown ==")
    compose("down", "-v", check=False)


def json_body(payload: Mapping[str, object]) -> bytes:
    return json.dumps(payload).encode("utf-8")

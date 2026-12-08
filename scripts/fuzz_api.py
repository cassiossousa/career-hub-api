#!/usr/bin/env python3
"""Bounded schemathesis contract fuzzing against a real Postgres + live app.

Brings up an ephemeral Postgres container, runs migrations, starts uvicorn on
an ephemeral port, then runs `schemathesis run` with a fixed example budget.
Requires Docker. See .agents/context/0009-toolkit-evidence-matrix.md.
"""

# ruff: noqa: S310 - every urllib call targets the fuzz API under test.

from __future__ import annotations

import argparse
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from testcontainers.community.postgres import PostgresContainer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.db_utils import plain_postgres_url
from scripts.fuzz_api_run import fuzz_env, run_schemathesis, upgrade_db
from scripts.fuzz_api_seed import seed_fuzz_target

ROOT = Path(__file__).resolve().parents[1]
API_KEY = "fuzz-api-key-0123456789abcdef012345"
HEALTH_TIMEOUT = 120


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def checked_urlopen(
    request: str | urllib.request.Request, *, timeout: int
) -> http.client.HTTPResponse:
    """Single suppression point: every call targets the loopback fuzz API."""
    resp = urllib.request.urlopen(request, timeout=timeout)
    if not isinstance(resp, http.client.HTTPResponse):
        resp.close()
        raise OSError("unexpected non-HTTP response")
    return resp


def wait_for_health(port: int) -> bool:
    deadline = time.monotonic() + HEALTH_TIMEOUT
    while time.monotonic() < deadline:
        try:
            with checked_urlopen(f"http://127.0.0.1:{port}/api/health", timeout=3) as resp:
                if resp.status == 200:
                    return True
        except OSError:
            pass
        time.sleep(1)
    return False


def wait_for_health_url(url: str) -> bool:
    deadline = time.monotonic() + HEALTH_TIMEOUT
    while time.monotonic() < deadline:
        try:
            with checked_urlopen(url, timeout=3) as resp:
                if resp.status == 200:
                    return True
        except OSError:
            pass
        time.sleep(1)
    return False


def external_mode(base_url: str) -> int:
    """Fuzz an already-running API; key comes from the API_KEY env var."""
    api_key = os.environ.get("API_KEY", "")
    if len(api_key) < 32:
        print("API_KEY env var (>=32 chars) is required with --base-url.", file=sys.stderr)
        return 2
    base = base_url.rstrip("/")
    if not wait_for_health_url(f"{base}/api/health"):
        print(f"Fuzz target did not become healthy at {base}.", file=sys.stderr)
        return 1
    return run_schemathesis(base, api_key)


class FuzzClient:
    """Best-effort JSON client for seeding the ephemeral fuzz target."""

    def __init__(self, base: str, api_key: str) -> None:
        self._base = base
        self._api_key = api_key

    def request(
        self, method: str, path: str, payload: dict[str, object] | None = None
    ) -> dict[str, object] | None:
        """Returns the JSON body, or None on transport/HTTP failure."""
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self._base}{path}",
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
        )
        try:
            with checked_urlopen(req, timeout=30) as resp:
                if resp.status >= 400:
                    return None
                body = resp.read()
                return json.loads(body) if body else {}
        except OSError:
            return None


def serve_and_fuzz(port: int, env: dict[str, str]) -> int:
    # pylint: disable-next=consider-using-with
    # `with Popen()` only closes pipes — it does not terminate the child;
    # the try/finally below owns the server lifecycle.
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "job_tracker_api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if not wait_for_health(port):
            print("Fuzz target did not become healthy.", file=sys.stderr)
            return 1
        base = f"http://127.0.0.1:{port}"
        seed_fuzz_target(FuzzClient(base, API_KEY))
        return run_schemathesis(base, API_KEY)
    finally:
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()


def ephemeral_mode() -> int:
    """Spin up ephemeral Postgres + uvicorn, then run schemathesis."""
    if shutil.which("docker") is None:
        print("Docker is required for API fuzzing.", file=sys.stderr)
        return 2
    port = _free_port()
    with PostgresContainer("postgres:16.16-alpine") as postgres:
        env = fuzz_env(plain_postgres_url(postgres.get_connection_url()), API_KEY)
        upgrade_rc = upgrade_db(env)
        if upgrade_rc != 0:
            return upgrade_rc
        return serve_and_fuzz(port, env)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default="",
        help="Fuzz an already-running API (e.g. `docker compose up`) instead of "
        "spinning up ephemeral Postgres + uvicorn. Reads the API key from the "
        "API_KEY environment variable.",
    )
    args = parser.parse_args()
    if args.base_url:
        return external_mode(args.base_url)
    return ephemeral_mode()


if __name__ == "__main__":
    sys.exit(main())

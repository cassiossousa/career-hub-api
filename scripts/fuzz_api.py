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

ROOT = Path(__file__).resolve().parents[1]
API_KEY = "fuzz-api-key-0123456789abcdef012345"
MAX_EXAMPLES = "60"
HEALTH_TIMEOUT = 120


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _urlopen(request: str | urllib.request.Request, *, timeout: int) -> http.client.HTTPResponse:
    """Single suppression point: every call targets the loopback fuzz API."""
    resp = urllib.request.urlopen(request, timeout=timeout)
    if not isinstance(resp, http.client.HTTPResponse):
        resp.close()
        raise OSError("unexpected non-HTTP response")
    return resp


def _wait_health(port: int) -> bool:
    deadline = time.monotonic() + HEALTH_TIMEOUT
    while time.monotonic() < deadline:
        try:
            with _urlopen(f"http://127.0.0.1:{port}/api/health", timeout=3) as resp:
                if resp.status == 200:
                    return True
        except OSError:
            pass
        time.sleep(1)
    return False


def _run_schemathesis(base: str, api_key: str) -> int:
    schemathesis = shutil.which("schemathesis")
    if schemathesis is None:
        print("schemathesis CLI not found on PATH (it ships with the dev deps).", file=sys.stderr)
        return 2
    env = os.environ.copy()
    # Schemathesis prints a Unicode banner; Windows consoles default to cp1252.
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return subprocess.run(
        [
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
        ],
        cwd=ROOT,
        env=env,
    ).returncode


def _wait_health_url(url: str) -> bool:
    deadline = time.monotonic() + HEALTH_TIMEOUT
    while time.monotonic() < deadline:
        try:
            with _urlopen(url, timeout=3) as resp:
                if resp.status == 200:
                    return True
        except OSError:
            pass
        time.sleep(1)
    return False


def _external_mode(base_url: str) -> int:
    """Fuzz an already-running API; key comes from the API_KEY env var."""
    api_key = os.environ.get("API_KEY", "")
    if len(api_key) < 32:
        print("API_KEY env var (>=32 chars) is required with --base-url.", file=sys.stderr)
        return 2
    base = base_url.rstrip("/")
    if not _wait_health_url(f"{base}/api/health"):
        print(f"Fuzz target did not become healthy at {base}.", file=sys.stderr)
        return 1
    return _run_schemathesis(base, api_key)


def _fuzz_env(db_url: str) -> dict[str, str]:
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["API_KEY"] = API_KEY
    env["ENVIRONMENT"] = "test"
    env["ENABLE_DOCS"] = "true"
    # Fetchers must not hit live third-party boards: a single
    # POST /api/ingestion/runs can scrape for minutes, far beyond the
    # schemathesis request timeout. Disabled fetchers record honest
    # failed runs, so the endpoint contract is still fully exercised.
    env["INGESTION_LIVE_FETCH"] = "false"
    return env


def _upgrade_db(env: dict[str, str]) -> int:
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


class _FuzzClient:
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
            with _urlopen(req, timeout=30) as resp:
                if resp.status >= 400:
                    return None
                body = resp.read()
                return json.loads(body) if body else {}
        except OSError:
            return None


def _seed_application(client: _FuzzClient, job_id: object) -> dict[str, object] | None:
    # Applications require an existing portfolio (service-level invariant).
    client.request(
        "PUT",
        "/api/portfolio",
        {"locale": "en", "basics": {"fullName": "Fuzz Seed"}},
    )
    application = client.request("POST", "/api/applications", {"jobId": job_id, "status": "saved"})
    if application is None or "id" not in application:
        print("fuzz seed: application creation failed", file=sys.stderr)
        return None
    return application


def _seed_contact_graph(client: _FuzzClient, app_id: object) -> None:
    contact = client.request("POST", "/api/contacts", {"name": "Fuzz Seed Contact"})
    contact_id = contact.get("id") if isinstance(contact, dict) else None
    if contact_id is None:
        return
    client.request("POST", f"/api/applications/{app_id}/contacts/{contact_id}")
    client.request(
        "POST",
        "/api/touchpoints",
        {
            "occurredOn": "2026-01-15",
            "applicationId": app_id,
            "contactId": contact_id,
        },
    )


def _seed(base: str, api_key: str) -> None:
    """Seed linked resources so stateful fuzzing reaches nested operations.

    Some operations need TWO parent ids at once (application+contact attach)
    or resources no endpoint chain can bootstrap (an apply run needs a
    ``saved`` application). OpenAPI links cannot express either, so the
    ephemeral target gets a small fixture up front — the same remedy the
    Schemathesis "missing test data" warning suggests.
    """
    client = _FuzzClient(base, api_key)
    job = client.request(
        "POST",
        "/api/jobs",
        {
            "source": "manual",
            "url": "https://example.com/fuzz-seed/job",
            "title": "Fuzz Seed Job",
            "company": "Fuzz Seed Co",
            "location": "Remote",
            "area": "backend",
            "level": "mid",
        },
    )
    if job is None or "id" not in job:
        print("fuzz seed: job creation failed; skipping dependent seeds", file=sys.stderr)
        return
    application = _seed_application(client, job["id"])
    if application is None:
        return
    app_id = application["id"]
    _seed_contact_graph(client, app_id)
    client.request("POST", f"/api/applications/{app_id}/apply")
    client.request(
        "PUT",
        "/api/facts/fuzz_seed_fact",
        {"category": "identity", "value": "Fuzz seed fact"},
    )


def _serve_and_fuzz(port: int, env: dict[str, str]) -> int:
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
        if not _wait_health(port):
            print("Fuzz target did not become healthy.", file=sys.stderr)
            return 1
        base = f"http://127.0.0.1:{port}"
        _seed(base, API_KEY)
        return _run_schemathesis(base, API_KEY)
    finally:
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()


def _ephemeral_mode() -> int:
    """Spin up ephemeral Postgres + uvicorn, then run schemathesis."""
    if shutil.which("docker") is None:
        print("Docker is required for API fuzzing.", file=sys.stderr)
        return 2
    port = _free_port()
    with PostgresContainer("postgres:16.16-alpine") as postgres:
        env = _fuzz_env(plain_postgres_url(postgres.get_connection_url()))
        upgrade_rc = _upgrade_db(env)
        if upgrade_rc != 0:
            return upgrade_rc
        return _serve_and_fuzz(port, env)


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
        return _external_mode(args.base_url)
    return _ephemeral_mode()


if __name__ == "__main__":
    sys.exit(main())

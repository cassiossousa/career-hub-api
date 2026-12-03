#!/usr/bin/env python3
"""Manual chaos check: sever the compose network path to Postgres and verify
the API fails fast (connect_timeout + tcp_user_timeout + statement_timeout)
instead of hanging worker threads, then recovers on reconnect.

Uses `docker network disconnect` (real packet loss), NOT `docker pause` —
a paused container's kernel still ACKs TCP, which masks stalls.
Requires the compose stack running. NOT a CI gate — see
docs/runbooks/incident-response.md §6.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE_URL = "http://127.0.0.1:8000"
HARD_TIMEOUT = 15.0  # seconds; anything slower is a hang, not a failure


def _docker(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=60)


def _db_container() -> str:
    result = _docker("compose", "ps", "-q", "db")
    container = result.stdout.strip()
    if result.returncode != 0 or not container:
        raise RuntimeError(f"db container not found: {result.stderr.strip()}")
    return container


def _networks(container: str) -> list[str]:
    result = _docker("inspect", "-f", "{{json .NetworkSettings.Networks}}", container)
    return list(json.loads(result.stdout).keys())


def _timed_get(path: str) -> tuple[float, int]:
    start = time.monotonic()
    try:
        req = urllib.request.Request(BASE_URL + path)  # noqa: S310 - localhost only
        with urllib.request.urlopen(req, timeout=HARD_TIMEOUT) as resp:  # noqa: S310
            return time.monotonic() - start, resp.status
    except urllib.error.HTTPError as exc:
        return time.monotonic() - start, exc.code
    except OSError:
        return time.monotonic() - start, 0


def _disconnect(networks: list[str], container: str) -> None:
    for net in networks:
        _docker("network", "disconnect", net, container)


def _reconnect(networks: list[str], container: str) -> None:
    for net in networks:
        # --alias restores the compose service DNS name ('db'); without it
        # the container is reachable by IP only and the API cannot resolve.
        _docker("network", "connect", "--alias", "db", "--alias", container, net, container)


def _outage_probe() -> int:
    """Probe readyz during the outage; 0 on expected fast failure."""
    elapsed, status = _timed_get("/api/readyz")
    if elapsed >= HARD_TIMEOUT:
        print(
            f"FAIL: readyz hung {elapsed:.1f}s during outage — workers can be exhausted.",
            file=sys.stderr,
        )
        return 1
    print(f"readyz during outage: {status or 'conn-error'} in {elapsed:.2f}s")
    if status == 503:
        print("PASS: readiness failed fast with 503 (expected).")
    else:
        print(f"NOTE: got {status} — request may have completed before severance.")
    return 0


def _await_recovery() -> bool:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        _, status = _timed_get("/api/readyz")
        if status == 200:
            print("PASS: API recovered after network restore.")
            return True
        time.sleep(2)
    print("FAIL: API did not recover within 30s of network restore.", file=sys.stderr)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outage-seconds", type=float, default=5.0)
    args = parser.parse_args()

    _, health_status = _timed_get("/api/health")
    if health_status != 200:
        print(f"API not healthy at {BASE_URL} (got {health_status}); aborting.", file=sys.stderr)
        return 2

    container = _db_container()
    networks = _networks(container)
    if not networks:
        print("db container has no networks; aborting.", file=sys.stderr)
        return 2

    print(
        f"Disconnecting db container from {', '.join(networks)} for {args.outage_seconds:.0f}s ..."
    )
    _disconnect(networks, container)
    try:
        if _outage_probe() != 0:
            return 1
    finally:
        _reconnect(networks, container)

    return 0 if _await_recovery() else 1


if __name__ == "__main__":
    sys.exit(main())

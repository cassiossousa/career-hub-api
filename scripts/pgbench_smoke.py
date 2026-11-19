#!/usr/bin/env python3
"""Manual pgbench smoke against the compose Postgres.

Creates a throwaway `pgbench_smoke` database inside the db container, runs a
short pgbench, then drops it — the app database is never touched.
Runbook tool, not a CI gate. See docs/runbooks/incident-response.md §6.
"""

from __future__ import annotations

import argparse
import subprocess
import sys

DB = "pgbench_smoke"


def _exec(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", "exec", "-T", "db", *args],
        capture_output=True,
        text=True,
        timeout=300,
        check=check,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clients", type=int, default=10)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--seconds", type=int, default=10)
    parser.add_argument("--scale", type=int, default=1)
    args = parser.parse_args()

    _exec("psql", "-U", "postgres", "-c", f"DROP DATABASE IF EXISTS {DB};")
    _exec("createdb", "-U", "postgres", DB)
    try:
        init = _exec(
            "pgbench",
            "-U",
            "postgres",
            "-h",
            "127.0.0.1",
            "-p",
            "5432",
            "-i",
            "-s",
            str(args.scale),
            DB,
            check=False,
        )
        if init.returncode != 0:
            print(init.stderr[-1000:], file=sys.stderr)
            return init.returncode
        result = _exec(
            "pgbench",
            "-U",
            "postgres",
            "-h",
            "127.0.0.1",
            "-p",
            "5432",
            "-c",
            str(args.clients),
            "-j",
            str(args.threads),
            "-T",
            str(args.seconds),
            "-s",
            str(args.scale),
            DB,
            check=False,
        )
        print(result.stdout[-3000:])
        if result.stderr:
            print(result.stderr[-1000:], file=sys.stderr)
        return result.returncode
    finally:
        _exec("psql", "-U", "postgres", "-c", f"DROP DATABASE IF EXISTS {DB};")


if __name__ == "__main__":
    sys.exit(main())

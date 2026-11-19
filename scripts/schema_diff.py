#!/usr/bin/env python3
"""Live-schema drift audit wrapper around migra.

`alembic check` (scripts/check_migration_drift.py) covers model-vs-migration
drift in CI. This script covers the ops case migra was built for: diffing two
LIVE databases (e.g. a prod snapshot vs a fresh `alembic upgrade head`) to catch
manual drift or out-of-order heads. Requires `migra` on PATH
(`uv tool install migra` or `pipx install migra`).

Usage:
    python scripts/schema_diff.py --source-url postgres://... --target-url postgres://...
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-url", required=True, help="Reference/live schema URL")
    parser.add_argument("--target-url", required=True, help="Schema to compare against")
    args = parser.parse_args()

    migra = shutil.which("migra")
    if migra is None:
        print(
            "migra not found on PATH. Install with `uv tool install migra`, then re-run.",
            file=sys.stderr,
        )
        return 2

    result = subprocess.run(
        [migra, "--unsafe", args.source_url, args.target_url],
    )
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())

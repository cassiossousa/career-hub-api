#!/usr/bin/env python3
"""Restore the latest local production dump into PROD_DATABASE_URL."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.db_utils import (
    DEFAULT_BACKUP_DIR,
    load_env_file,
    pg_restore_argv,
    require_env,
    resolve_backup_dir,
    resolve_tool,
    run,
    validate_dump,
)


def latest_dump(backup_dir: Path, prefix: str) -> Path:
    dumps = sorted(backup_dir.glob(f"{prefix}-*.dump"), key=lambda path: path.name, reverse=True)
    if not dumps:
        raise SystemExit(f"No backups found in {backup_dir} matching {prefix}-*.dump")
    return dumps[0]


def main() -> int:
    load_env_file()

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup-dir", default=str(DEFAULT_BACKUP_DIR))
    parser.add_argument("--prefix", default="prod")
    parser.add_argument("--pg-restore", default="pg_restore")
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Required to perform the destructive restore.",
    )
    args = parser.parse_args()

    prod_url = require_env("PROD_DATABASE_URL")
    backup_dir = resolve_backup_dir(args.backup_dir)
    dump_path = latest_dump(backup_dir, args.prefix)
    pg_restore = resolve_tool(args.pg_restore)

    print(f"Latest backup: {dump_path}")
    print("Target: PROD_DATABASE_URL")
    if not args.yes:
        print("Dry run only. Re-run with --yes to restore this dump into PROD_DATABASE_URL.")
        return 0

    validate_dump(pg_restore, dump_path)
    run(pg_restore_argv(pg_restore, prod_url, dump_path))
    print(f"Restore complete: {dump_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

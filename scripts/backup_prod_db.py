#!/usr/bin/env python3
"""Back up the production Postgres database to a local pg_dump custom-format file."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from datetime import UTC, datetime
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


def truthy(value: str | None) -> bool:
    return bool(value and value.strip().lower() in {"1", "true", "yes", "on"})


def utc_timestamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def prune_backups(backup_dir: Path, prefix: str, retention: int) -> None:
    dumps = sorted(backup_dir.glob(f"{prefix}-*.dump"), key=lambda path: path.name)
    for old_dump in dumps[:-retention]:
        old_dump.unlink()
        print(f"Pruned old backup: {old_dump}")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup-dir", default=str(DEFAULT_BACKUP_DIR))
    parser.add_argument("--prefix", default="prod")
    parser.add_argument(
        "--retention",
        type=int,
        default=int(os.environ.get("BACKUP_RETENTION", "30")),
        help="Number of timestamped dumps to keep (default: 30).",
    )
    parser.add_argument("--pg-dump", default="pg_dump")
    parser.add_argument("--pg-restore", default="pg_restore")
    parser.add_argument(
        "--sync-local",
        action="store_true",
        help="Also restore the new dump into LOCAL_DATABASE_URL (destructive to that database).",
    )
    return parser.parse_args()


def _dump(prod_url: str, pg_dump: str, tmp_path: Path, final_path: Path) -> None:
    print(f"Dumping production database to {final_path}")
    try:
        run(
            [
                pg_dump,
                "--format=custom",
                "--compress=9",
                "--no-owner",
                "--no-privileges",
                "--file",
                str(tmp_path),
                "--dbname",
                prod_url,
            ]
        )
        if tmp_path.stat().st_size == 0:
            raise RuntimeError("pg_dump produced an empty backup file")
        tmp_path.replace(final_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _validate(pg_restore: str | None, final_path: Path) -> None:
    if pg_restore:
        validate_dump(pg_restore, final_path)
        print("Backup archive validated with pg_restore --list")


def _sync_local(pg_restore: str | None, final_path: Path) -> None:
    if pg_restore is None:
        return
    target_url = require_env("LOCAL_DATABASE_URL")
    print("Restoring dump into LOCAL_DATABASE_URL target")
    run(pg_restore_argv(pg_restore, target_url, final_path))
    print("Local database synchronized from production dump")


def main() -> int:
    load_env_file()
    args = _parse_args()

    prod_url = require_env("PROD_DATABASE_URL")
    sync_local = args.sync_local or truthy(os.environ.get("SYNC_LOCAL"))
    local_url = os.environ.get("LOCAL_DATABASE_URL")
    if sync_local and not local_url:
        raise SystemExit("--sync-local requires LOCAL_DATABASE_URL")

    backup_dir = resolve_backup_dir(args.backup_dir)

    timestamp = utc_timestamp()
    final_path = backup_dir / f"{args.prefix}-{timestamp}.dump"
    tmp_path = backup_dir / f".{final_path.name}.tmp"

    pg_dump = resolve_tool(args.pg_dump)
    pg_restore = resolve_tool(args.pg_restore) if sync_local else shutil.which(args.pg_restore)

    _dump(prod_url, pg_dump, tmp_path, final_path)
    _validate(pg_restore, final_path)
    if sync_local:
        _sync_local(pg_restore, final_path)

    prune_backups(backup_dir, args.prefix, max(1, args.retention))
    print(f"Backup complete: {final_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

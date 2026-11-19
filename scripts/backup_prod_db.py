#!/usr/bin/env python3
"""Back up the production Postgres database to a local pg_dump custom-format file."""

import argparse
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BACKUP_DIR = ROOT / "backups"
ENV_FILE = ROOT / ".env"


def load_env_file() -> None:
    if not ENV_FILE.exists():
        return
    for raw_line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"Missing required environment variable: {name}")
    return value


def truthy(value: str | None) -> bool:
    return bool(value and value.strip().lower() in {"1", "true", "yes", "on"})


def resolve_tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise SystemExit(f"Required executable not found on PATH: {name}")
    return path


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def prune_backups(backup_dir: Path, prefix: str, retention: int) -> None:
    dumps = sorted(backup_dir.glob(f"{prefix}-*.dump"), key=lambda path: path.name)
    for old_dump in dumps[:-retention]:
        old_dump.unlink()
        print(f"Pruned old backup: {old_dump}")


def main() -> int:
    load_env_file()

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
    args = parser.parse_args()

    prod_url = require_env("PROD_DATABASE_URL")
    sync_local = args.sync_local or truthy(os.environ.get("SYNC_LOCAL"))
    local_url = os.environ.get("LOCAL_DATABASE_URL")
    if sync_local and not local_url:
        raise SystemExit("--sync-local requires LOCAL_DATABASE_URL")

    backup_dir = Path(args.backup_dir).expanduser()
    if not backup_dir.is_absolute():
        backup_dir = ROOT / backup_dir
    backup_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    final_path = backup_dir / f"{args.prefix}-{timestamp}.dump"
    tmp_path = backup_dir / f".{final_path.name}.tmp"

    pg_dump = resolve_tool(args.pg_dump)
    pg_restore = resolve_tool(args.pg_restore) if sync_local else shutil.which(args.pg_restore)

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

    if pg_restore:
        subprocess.run(
            [pg_restore, "--list", str(final_path)],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        print("Backup archive validated with pg_restore --list")

    if sync_local:
        print("Restoring dump into LOCAL_DATABASE_URL target")
        run(
            [
                pg_restore,
                "--clean",
                "--if-exists",
                "--no-owner",
                "--no-privileges",
                "--exit-on-error",
                "--dbname",
                local_url,
                str(final_path),
            ]
        )
        print("Local database synchronized from production dump")

    prune_backups(backup_dir, args.prefix, max(1, args.retention))
    print(f"Backup complete: {final_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

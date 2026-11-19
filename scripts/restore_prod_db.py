#!/usr/bin/env python3
"""Restore the latest local production dump into PROD_DATABASE_URL."""

import argparse
import os
import shutil
import subprocess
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


def resolve_tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise SystemExit(f"Required executable not found on PATH: {name}")
    return path


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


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
    backup_dir = Path(args.backup_dir).expanduser()
    if not backup_dir.is_absolute():
        backup_dir = ROOT / backup_dir
    dump_path = latest_dump(backup_dir, args.prefix)
    pg_restore = resolve_tool(args.pg_restore)

    print(f"Latest backup: {dump_path}")
    print("Target: PROD_DATABASE_URL")
    if not args.yes:
        print("Dry run only. Re-run with --yes to restore this dump into PROD_DATABASE_URL.")
        return 0

    subprocess.run([pg_restore, "--list", str(dump_path)], check=True, stdout=subprocess.DEVNULL)
    run(
        [
            pg_restore,
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            "--exit-on-error",
            "--dbname",
            prod_url,
            str(dump_path),
        ]
    )
    print(f"Restore complete: {dump_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

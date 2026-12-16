"""Shared helpers for the database backup/restore scripts."""

from __future__ import annotations

import os
import shutil
import subprocess
from datetime import UTC, datetime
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


def validate_dump(pg_restore: str, dump_path: Path) -> None:
    subprocess.run([pg_restore, "--list", str(dump_path)], check=True, stdout=subprocess.DEVNULL)


def pg_restore_argv(pg_restore: str, db_url: str, dump_path: Path) -> list[str]:
    return [
        pg_restore,
        "--clean",
        "--if-exists",
        "--no-owner",
        "--no-privileges",
        "--exit-on-error",
        "--dbname",
        db_url,
        str(dump_path),
    ]


def resolve_backup_dir(raw: str) -> Path:
    backup_dir = Path(raw).expanduser()
    if not backup_dir.is_absolute():
        backup_dir = ROOT / backup_dir
    backup_dir.mkdir(parents=True, exist_ok=True)
    return backup_dir


def plain_postgres_url(url: str) -> str:
    """Strip SQLAlchemy driver prefixes for tools expecting libpq URLs."""
    for prefix in (
        "postgresql+psycopg2://",
        "postgresql+psycopg://",
        "postgresql://",
        "postgres://",
    ):
        if url.startswith(prefix):
            return "postgresql://" + url[len(prefix) :]
    return url


def utc_timestamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def latest_dump(backup_dir: Path, prefix: str) -> Path:
    dumps = sorted(backup_dir.glob(f"{prefix}-*.dump"), key=lambda path: path.name, reverse=True)
    if not dumps:
        raise SystemExit(f"No backups found in {backup_dir} matching {prefix}-*.dump")
    return dumps[0]


def prune_backups(backup_dir: Path, prefix: str, retention: int) -> None:
    dumps = sorted(backup_dir.glob(f"{prefix}-*.dump"), key=lambda path: path.name)
    for old_dump in dumps[:-retention]:
        old_dump.unlink()
        print(f"Pruned old backup: {old_dump}")

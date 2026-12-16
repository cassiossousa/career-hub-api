"""Tests for the pure helpers in scripts/restore_prod_db.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts import restore_prod_db


def _dump(directory: Path, name: str) -> Path:
    path = directory / name
    path.write_bytes(b"dump")
    return path


def test_latest_dump_returns_newest_matching(tmp_path: Path) -> None:
    _dump(tmp_path, "prod-20240101T000000Z.dump")
    newest = _dump(tmp_path, "prod-20240301T000000Z.dump")
    _dump(tmp_path, "prod-20240201T000000Z.dump")
    _dump(tmp_path, "staging-20240401T000000Z.dump")
    assert restore_prod_db.latest_dump(tmp_path, "prod") == newest


def test_latest_dump_exits_when_no_match(tmp_path: Path) -> None:
    _dump(tmp_path, "staging-20240101T000000Z.dump")
    with pytest.raises(SystemExit, match="No backups found"):
        restore_prod_db.latest_dump(tmp_path, "prod")

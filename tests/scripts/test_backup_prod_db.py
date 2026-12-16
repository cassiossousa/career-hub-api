"""Tests for the pure helpers in scripts/backup_prod_db.py."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from scripts import backup_prod_db


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, False),
        ("", False),
        ("0", False),
        ("false", False),
        ("no", False),
        ("off", False),
        ("1", True),
        ("true", True),
        ("YES", True),
        (" on ", True),
    ],
)
def test_truthy(value: str | None, expected: bool) -> None:
    assert backup_prod_db.truthy(value) is expected


def test_utc_timestamp_format() -> None:
    assert re.fullmatch(r"\d{8}T\d{6}Z", backup_prod_db.utc_timestamp())


def test_prune_backups_keeps_newest(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    names = (
        "prod-20240101T000000Z.dump",
        "prod-20240201T000000Z.dump",
        "prod-20240301T000000Z.dump",
    )
    for name in names:
        (tmp_path / name).write_bytes(b"dump")
    (tmp_path / "other-20240101T000000Z.dump").write_bytes(b"dump")
    backup_prod_db.prune_backups(tmp_path, "prod", retention=2)
    remaining = sorted(p.name for p in tmp_path.glob("*.dump"))
    assert remaining == [
        "other-20240101T000000Z.dump",
        "prod-20240201T000000Z.dump",
        "prod-20240301T000000Z.dump",
    ]
    assert "Pruned old backup" in capsys.readouterr().out


def test_prune_backups_noop_under_retention(tmp_path: Path) -> None:
    (tmp_path / "prod-20240101T000000Z.dump").write_bytes(b"dump")
    backup_prod_db.prune_backups(tmp_path, "prod", retention=5)
    assert list(tmp_path.glob("*.dump"))

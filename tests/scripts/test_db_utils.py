"""Tests for the pure helpers in scripts/db_utils.py."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import db_utils


def test_require_env_returns_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JT_TEST_VAR", "secret")
    assert db_utils.require_env("JT_TEST_VAR") == "secret"


def test_require_env_missing_exits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JT_MISSING_VAR", raising=False)
    with pytest.raises(SystemExit, match="JT_MISSING_VAR"):
        db_utils.require_env("JT_MISSING_VAR")


def test_resolve_tool_finds_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    assert db_utils.resolve_tool("pg_dump") == "/usr/bin/pg_dump"


def test_resolve_tool_missing_exits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(SystemExit, match="pg_dump"):
        db_utils.resolve_tool("pg_dump")


def test_plain_postgres_url_strips_driver_prefix() -> None:
    assert (
        db_utils.plain_postgres_url("postgresql+psycopg://user:pw@host:5432/db")
        == "postgresql://user:pw@host:5432/db"
    )
    assert db_utils.plain_postgres_url("postgresql://host/db") == "postgresql://host/db"


def test_pg_restore_argv_flags() -> None:
    argv = db_utils.pg_restore_argv("/usr/bin/pg_restore", "postgresql://h/db", Path("d.sql"))
    assert argv[0] == "/usr/bin/pg_restore"
    for flag in ("--clean", "--if-exists", "--no-owner", "--no-privileges", "--exit-on-error"):
        assert flag in argv
    assert "postgresql://h/db" in argv
    assert argv[-1] == "d.sql"


def test_resolve_backup_dir_absolute(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "backups"
    resolved = db_utils.resolve_backup_dir(str(target))
    assert resolved == target
    assert target.is_dir()


def test_resolve_backup_dir_relative_uses_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(db_utils, "ROOT", tmp_path / "root")
    resolved = db_utils.resolve_backup_dir("rel/backups")
    assert resolved == tmp_path / "root" / "rel" / "backups"
    assert resolved.is_dir()


def test_run_invokes_subprocess(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kw: object) -> subprocess.CompletedProcess[list[str]]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    db_utils.run(["echo", "hi"])
    assert calls == [["echo", "hi"]]


def test_load_env_file_sets_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text('# comment\nEMPTY=\nQUOTED="v1"\nPLAIN=v2\n', encoding="utf-8")
    monkeypatch.setattr(db_utils, "ENV_FILE", env)
    for name in ("QUOTED", "PLAIN", "EMPTY"):
        monkeypatch.delenv(name, raising=False)
    db_utils.load_env_file()
    assert os.environ["QUOTED"] == "v1"
    assert os.environ["PLAIN"] == "v2"
    assert os.environ["EMPTY"] == ""

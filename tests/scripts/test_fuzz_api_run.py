"""Tests for scripts/fuzz_api_run.py subprocess/env helpers."""

from __future__ import annotations

import shutil
import subprocess
from unittest.mock import MagicMock

import pytest

from scripts import fuzz_api as fuzz_api_run


def test_run_schemathesis_missing_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda *a, **k: None)
    assert fuzz_api_run.run_schemathesis("http://127.0.0.1:1", "k" * 32) == 2


def test_run_schemathesis_invokes_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda *a, **k: "/usr/bin/schemathesis")
    seen: dict[str, object] = {}

    def _run(argv: list[str], **kwargs: object) -> MagicMock:
        seen["argv"] = argv
        seen["cwd"] = kwargs.get("cwd")
        return MagicMock(returncode=0)

    monkeypatch.setattr(subprocess, "run", _run)
    assert fuzz_api_run.run_schemathesis("http://127.0.0.1:1", "k" * 32) == 0
    argv = seen["argv"]
    assert isinstance(argv, list)
    assert "--max-examples" in argv
    assert "Authorization: Bearer " + "k" * 32 in argv
    assert "--seed" not in argv
    assert seen["cwd"] == fuzz_api_run.ROOT


def test_run_schemathesis_seed_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda *a, **k: "/usr/bin/schemathesis")
    monkeypatch.setenv("SCHEMATHESIS_SEED", "42")
    seen: dict[str, object] = {}

    def _run(argv: list[str], **kwargs: object) -> MagicMock:
        seen["argv"] = argv
        return MagicMock(returncode=0)

    monkeypatch.setattr(subprocess, "run", _run)
    assert fuzz_api_run.run_schemathesis("http://127.0.0.1:1", "k" * 32) == 0
    argv = seen["argv"]
    assert isinstance(argv, list)
    assert argv[argv.index("--seed") + 1] == "42"


def test_fuzz_env_sets_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXISTING_VAR", "keep")
    env = fuzz_api_run.fuzz_env("postgres://u:p@h/db", "k" * 32)
    assert env["DATABASE_URL"] == "postgres://u:p@h/db"
    assert env["API_KEY"] == "k" * 32
    assert env["ENVIRONMENT"] == "test"
    assert env["ENABLE_DOCS"] == "true"
    assert env["INGESTION_LIVE_FETCH"] == "false"
    assert env["EXISTING_VAR"] == "keep"


def test_upgrade_db_success(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: MagicMock(returncode=0, stdout="", stderr=""),
    )
    assert fuzz_api_run.upgrade_db({"DATABASE_URL": "x"}) == 0


def test_upgrade_db_failure_prints_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: MagicMock(returncode=1, stdout="out", stderr="err"),
    )
    assert fuzz_api_run.upgrade_db({}) == 1
    assert "outerr" in capsys.readouterr().err


def test_upgrade_db_propagates_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    def _timeout(*a: object, **k: object) -> None:
        raise subprocess.TimeoutExpired(cmd="alembic", timeout=300)

    monkeypatch.setattr(subprocess, "run", _timeout)
    with pytest.raises(subprocess.TimeoutExpired):
        fuzz_api_run.upgrade_db({})

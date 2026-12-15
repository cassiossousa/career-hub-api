"""Tests for the pure helpers in scripts/audit_deep.py."""

from __future__ import annotations

import json
import subprocess

import pytest

from scripts import audit_deep
from scripts.audit_deep import _tally


def test_json_body_encodes_utf8() -> None:
    body = audit_deep.json_body({"name": "café", "n": 1})
    assert json.loads(body) == {"name": "café", "n": 1}
    assert isinstance(body, bytes)


def test_tally_counts_failures() -> None:
    assert _tally(True) == 0
    assert _tally(False) == 1


def test_check_prints_pass_and_returns_true(capsys: pytest.CaptureFixture[str]) -> None:
    assert audit_deep.check("probe", True, "detail") is True
    out = capsys.readouterr().out
    assert "PASS probe" in out
    assert "detail" in out


def test_check_prints_fail_and_returns_false(capsys: pytest.CaptureFixture[str]) -> None:
    assert audit_deep.check("probe", False) is False
    out = capsys.readouterr().out
    assert "FAIL probe" in out


def test_teardown_skips_when_keep_up_set(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("AUDIT_DEEP_KEEP_UP", "1")
    calls: list[tuple[str, ...]] = []

    def fake_compose(*args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(audit_deep, "compose", fake_compose)
    audit_deep.teardown()
    assert calls == []
    assert "teardown skipped" in capsys.readouterr().out


def test_teardown_composes_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AUDIT_DEEP_KEEP_UP", raising=False)
    calls: list[tuple[str, ...]] = []

    def fake_compose(*args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(audit_deep, "compose", fake_compose)
    audit_deep.teardown()
    assert calls == [("down", "-v")]

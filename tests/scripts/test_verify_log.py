"""Unit tests for the docker-style verify gate logger."""

from __future__ import annotations

import io
import sys
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace

import pytest

from scripts.verify_log import _colorize, _timestamp, log_line


def test_timestamp_is_iso_utc() -> None:
    stamp = _timestamp()
    assert stamp.endswith("Z")
    assert "T" in stamp


def test_log_line_plain_format_without_tty() -> None:
    out = io.StringIO()
    with redirect_stdout(out):
        log_line("INFO", "comp", "hello")
    line = out.getvalue().strip()
    assert "[INFO ] [comp] hello" in line
    assert "\x1b[" not in line


def test_log_line_error_goes_to_stderr() -> None:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        log_line("ERROR", "comp", "boom")
    assert out.getvalue() == ""
    assert "[ERROR] [comp] boom" in err.getvalue()


def test_colorize_wraps_level_when_tty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdout", SimpleNamespace(isatty=lambda: True))
    assert _colorize("INFO", "INFO ") == "\x1b[34mINFO \x1b[0m"
    assert _colorize("ERROR", "ERROR") == "\x1b[31mERROR\x1b[0m"

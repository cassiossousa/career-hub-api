"""Tests for scripts/check_gate_lib.py shared gate helpers."""

from __future__ import annotations

import pytest

from scripts.check_gate_lib import BaselineDiffMessages, report_baseline_diff

_MESSAGES = BaselineDiffMessages(
    added="NEW VIOLATIONS:",
    reduced="SHRUNK BASELINE:",
    summary="gate: clean",
)


def test_added_lines_fail_and_print_to_stderr(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = report_baseline_diff(["  a.py: 2 found, 1 baselined"], [], _MESSAGES)
    assert rc == 1
    captured = capsys.readouterr()
    assert "NEW VIOLATIONS:" in captured.err
    assert "a.py: 2 found, 1 baselined" in captured.err
    assert captured.out == ""


def test_reduced_lines_pass_and_print_to_stdout(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = report_baseline_diff([], ["  a.py: 0 found, 1 baselined"], _MESSAGES)
    assert rc == 0
    captured = capsys.readouterr()
    assert "SHRUNK BASELINE:" in captured.out
    assert "a.py: 0 found, 1 baselined" in captured.out
    assert "gate: clean" in captured.out


def test_clean_tree_prints_summary_only(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = report_baseline_diff([], [], _MESSAGES)
    assert rc == 0
    captured = capsys.readouterr()
    assert captured.out == "gate: clean\n"
    assert captured.err == ""

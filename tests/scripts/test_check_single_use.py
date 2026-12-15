"""Specs for scripts/check_single_use.py CLI entry point."""

from __future__ import annotations

import runpy

import pytest

from scripts import check_single_use as gate


class TestCli:
    def test_main_clean_exits_zero(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(gate, "build_modules", dict)
        monkeypatch.setattr(gate, "evaluate", lambda modules: ([], []))
        assert gate.main() == 0
        assert "Single-use check OK" in capsys.readouterr().out

    def test_main_violations_exit_one_and_report(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(gate, "build_modules", dict)
        monkeypatch.setattr(
            gate,
            "evaluate",
            lambda modules: (
                ["scripts/x_utils.py (no consumers)"],
                ["a.py:f (only consumer: b.py)"],
            ),
        )
        assert gate.main() == 1
        err = capsys.readouterr().err
        assert "R1 helper module" in err
        assert "R2 single-consumer symbol" in err
        assert "violation(s)" in err

    def test_real_repo_scan_is_clean(self) -> None:
        # The gate must pass on the repo it guards — catches both rule
        # regressions and scan breakage on real-world import shapes.
        modules = gate.build_modules()
        r1, r2 = gate.evaluate(modules)
        assert r1 == []
        assert r2 == []

    def test_main_block_entrypoint_exits_zero(self) -> None:
        with pytest.raises(SystemExit) as exc_info:
            runpy.run_module("scripts.check_single_use", run_name="__main__")
        assert exc_info.value.code == 0

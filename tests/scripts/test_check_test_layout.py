"""Tests for scripts/check_test_layout.py test-tree rules."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from scripts import check_test_layout as layout
from scripts.check_test_layout import _unit_layer


@pytest.fixture(autouse=True)
def _clean_violations() -> Iterator[None]:
    layout.violations.clear()
    yield
    layout.violations.clear()


def _write_probe(rel: str, source: str) -> Path:
    path = layout.TESTS / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path


def _remove(path: Path) -> None:
    path.unlink(missing_ok=True)
    for parent in path.parents:
        if parent == layout.TESTS:
            break
        try:
            parent.rmdir()
        except OSError:
            break


class TestUnitLayer:
    def test_maps_layer_dirs(self) -> None:
        path = layout.TESTS / "unit" / "domain" / "test_jobs.py"
        assert _unit_layer(("unit", "domain", "test_jobs.py"), path) == "domain"

    def test_rejects_unknown_layer(self) -> None:
        path = layout.TESTS / "unit" / "misc" / "test_x.py"
        assert _unit_layer(("unit", "misc", "test_x.py"), path) is None


class TestCheckTestFile:
    def test_clean_file_adds_no_violations(self) -> None:
        before = len(layout.violations)
        layout.check_test_file(layout.TESTS / "unit" / "domain" / "test_jobs.py")
        assert len(layout.violations) == before

    def test_flags_file_outside_layer_dirs(self) -> None:
        probe = _write_probe("unit/notalayer/test_probe_tmp.py", "X = 1\n")
        try:
            layout.check_test_file(probe)
        finally:
            _remove(probe)
        assert any("must live at tests/unit/" in v for v in layout.violations)

    def test_flags_upward_import_in_unit_domain(self) -> None:
        probe = _write_probe(
            "unit/domain/test_probe_tmp.py",
            "import job_tracker_api.services.jobs\n",
        )
        try:
            layout.check_test_file(probe)
        finally:
            _remove(probe)
        assert any("job_tracker_api.services" in v for v in layout.violations)

"""Tests for scripts/test_changed_graph.py import-graph helpers."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from scripts.test_changed_graph import imports_of, module_name_for


class TestModuleNameFor:
    def test_maps_src_file_to_dotted_module(self) -> None:
        assert (
            module_name_for("src/job_tracker_api/domain/jobs.py") == "job_tracker_api.domain.jobs"
        )

    def test_maps_package_init_to_package(self) -> None:
        assert module_name_for("src/job_tracker_api/domain/__init__.py") == "job_tracker_api.domain"

    def test_rejects_paths_outside_src(self) -> None:
        assert module_name_for("tests/unit/domain/test_jobs.py") is None
        assert module_name_for("scripts/test_changed.py") is None
        assert module_name_for("src/other/mod.py") is None


class TestImportsOf:
    def _write(self, tmp_path: Path, name: str, source: str) -> Path:
        path = tmp_path / name
        path.write_text(textwrap.dedent(source), encoding="utf-8")
        return path

    def test_collects_absolute_package_imports(self, tmp_path: Path) -> None:
        path = self._write(
            tmp_path,
            "mod.py",
            """
            import job_tracker_api.domain.jobs
            from job_tracker_api.services import jobs as svc
            from job_tracker_api.domain import validation
            import os
            """,
        )
        found = imports_of(path, "job_tracker_api.x.mod")
        assert "job_tracker_api.domain.jobs" in found
        assert "job_tracker_api.services.jobs" in found
        assert "job_tracker_api.domain.validation" in found
        assert not any(name == "os" for name in found)

    def test_resolves_relative_imports(self, tmp_path: Path) -> None:
        path = self._write(
            tmp_path,
            "mod.py",
            """
            from . import sibling
            from ..domain import jobs
            from .sub import thing
            """,
        )
        # Module job_tracker_api.services.mod: "." -> services, ".." -> package root.
        found = imports_of(path, "job_tracker_api.services.mod")
        assert "job_tracker_api.services.sibling" in found
        assert "job_tracker_api.domain.jobs" in found
        assert "job_tracker_api.services.sub.thing" in found

    def test_init_relative_import_uses_package_itself(self, tmp_path: Path) -> None:
        path = self._write(
            tmp_path,
            "__init__.py",
            "from . import jobs\n",
        )
        found = imports_of(path, "job_tracker_api.domain")
        assert "job_tracker_api.domain.jobs" in found

    def test_syntax_error_propagates(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, "bad.py", "def broken(:\n")
        with pytest.raises(SyntaxError):
            imports_of(path, "job_tracker_api.bad")

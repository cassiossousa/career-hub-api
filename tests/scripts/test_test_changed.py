"""Tests for scripts/test_changed.py selection logic and import graph."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from scripts import test_changed
from scripts.test_changed import imports_of, module_name_for


class TestSelectTests:
    def test_unscoped_change_falls_back(self) -> None:
        targets, note = test_changed.select_tests({"pyproject.toml"}, with_integration=False)
        assert targets is None
        assert "unscoped" in note

    def test_conftest_change_falls_back(self) -> None:
        targets, _ = test_changed.select_tests({"tests/unit/conftest.py"}, with_integration=False)
        assert targets is None

    def test_support_helper_change_falls_back(self) -> None:
        targets, _ = test_changed.select_tests(
            {"tests/support/fakes/jobs.py"}, with_integration=False
        )
        assert targets is None

    def test_changed_test_file_runs_directly(self) -> None:
        targets, note = test_changed.select_tests(
            {"tests/unit/domain/test_jobs.py"}, with_integration=False
        )
        assert targets == ["tests/unit/domain/test_jobs.py"]
        assert note == ""

    def test_load_test_change_is_ignored(self) -> None:
        targets, note = test_changed.select_tests(
            {"tests/load/locustfile.py"}, with_integration=False
        )
        assert targets == []
        assert "no pytest-relevant" in note

    def test_src_change_selects_dependent_specs(self) -> None:
        targets, note = test_changed.select_tests(
            {"src/job_tracker_api/domain/jobs.py"}, with_integration=False
        )
        assert note == ""
        assert targets is not None
        assert "tests/unit/domain/test_jobs.py" in targets
        assert all(t.startswith("tests/") for t in targets)

    def test_transitive_import_closure_selects_service_specs(self) -> None:
        # test_apply_llm.py never imports domain.apply_answers directly; it is
        # reached through services.apply_llm_cover -> domain.apply_answers.
        targets, note = test_changed.select_tests(
            {"src/job_tracker_api/domain/apply_answers.py"}, with_integration=False
        )
        assert note == ""
        assert targets is not None
        assert "tests/unit/services/test_apply_llm.py" in targets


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


class TestImportGraphEdges:
    def test_relative_import_beyond_package_top_is_ignored(self, tmp_path: Path) -> None:
        path = tmp_path / "mod.py"
        path.write_text("from ...deep import thing\n", encoding="utf-8")
        # job_tracker_api.mod has a one-part package; level 3 climbs past it.
        assert imports_of(path, "job_tracker_api.mod") == set()

    def test_non_package_absolute_imports_ignored(self, tmp_path: Path) -> None:
        path = tmp_path / "mod.py"
        path.write_text("from os import path as p\nimport sys\n", encoding="utf-8")
        assert imports_of(path, "job_tracker_api.mod") == set()

    def test_init_relative_beyond_top_ignored(self, tmp_path: Path) -> None:
        path = tmp_path / "__init__.py"
        path.write_text("from .. import sibling\n", encoding="utf-8")
        # job_tracker_api is the top package; ".." has nowhere to go.
        assert imports_of(path, "job_tracker_api") == set()

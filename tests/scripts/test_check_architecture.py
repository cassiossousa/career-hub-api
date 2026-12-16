"""Tests for scripts/check_architecture.py layer, env, and test-tree rules."""

from __future__ import annotations

import ast
import textwrap
from collections.abc import Iterator
from pathlib import Path

import pytest

from scripts import check_architecture as arch
from scripts.check_architecture import (
    _check_api,
    _check_domain,
    _check_env_access,
    _check_services,
    _unit_layer,
    module_imports,
)


@pytest.fixture(autouse=True)
def _clean_violations() -> Iterator[None]:
    arch.violations.clear()
    yield
    arch.violations.clear()


def _imports(source: str) -> list[str]:
    return module_imports(ast.parse(textwrap.dedent(source)))


class TestModuleImports:
    def test_collects_plain_and_from_imports(self) -> None:
        found = _imports("""
            import os
            import job_tracker_api.domain.jobs
            from job_tracker_api.services import apply_runs
            from job_tracker_api import domain
            """)
        assert "os" in found
        assert "job_tracker_api.domain.jobs" in found
        assert "job_tracker_api.services" in found
        assert "job_tracker_api" in found

    def test_type_checking_imports_are_skipped(self) -> None:
        found = _imports("""
            from __future__ import annotations
            from typing import TYPE_CHECKING

            if TYPE_CHECKING:
                import job_tracker_api.api.routes
                from job_tracker_api.services import secret

            import job_tracker_api.domain.jobs
            """)
        assert "job_tracker_api.domain.jobs" in found
        assert "job_tracker_api.api.routes" not in found
        assert "job_tracker_api.services.secret" not in found


class TestDomainRules:
    def test_domain_rejects_framework_import(self) -> None:
        _check_domain(Path("jobs.py"), "sqlalchemy")
        assert arch.violations

    def test_domain_allows_intra_domain_and_stdlib(self) -> None:
        _check_domain(Path("jobs.py"), "job_tracker_api.domain.validation")
        _check_domain(Path("jobs.py"), "dataclasses")
        assert arch.violations == []


class TestServicesRules:
    def test_services_reject_persistence_framework(self) -> None:
        _check_services(Path("svc.py"), "sqlalchemy")
        _check_services(Path("svc.py"), "job_tracker_api.api.routes")
        assert len(arch.violations) == 2

    def test_services_allows_domain_imports(self) -> None:
        _check_services(Path("svc.py"), "job_tracker_api.domain.jobs")
        assert arch.violations == []


class TestApiRules:
    def test_api_rejects_persistence_modules(self) -> None:
        _check_api(Path("routes.py"), "job_tracker_api.infrastructure.repositories")
        _check_api(Path("routes.py"), "sqlalchemy.orm")
        assert len(arch.violations) == 2

    def test_api_allows_services(self) -> None:
        _check_api(Path("routes.py"), "job_tracker_api.services.jobs")
        assert arch.violations == []


class TestEnvAccess:
    def _tree(self, source: str) -> ast.AST:
        return ast.parse(textwrap.dedent(source))

    def test_flags_os_environ_outside_config(self) -> None:
        _check_env_access(Path("services/svc.py"), self._tree("import os\nX = os.environ['A']\n"))
        assert arch.violations

    def test_flags_os_getenv(self) -> None:
        _check_env_access(Path("main.py"), self._tree("import os\nos.getenv('X')\n"))
        assert arch.violations

    def test_ignores_clean_module(self) -> None:
        _check_env_access(Path("main.py"), self._tree("X = 1\n"))
        assert arch.violations == []


class TestUnitLayer:
    def test_maps_layer_dirs(self) -> None:
        path = arch.TESTS / "unit" / "domain" / "test_jobs.py"
        assert _unit_layer(("unit", "domain", "test_jobs.py"), path) == "domain"

    def test_rejects_unknown_layer(self) -> None:
        path = arch.TESTS / "unit" / "misc" / "test_x.py"
        assert _unit_layer(("unit", "misc", "test_x.py"), path) is None


def _write_probe(rel: str, source: str) -> Path:
    path = arch.TESTS / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path


def _remove(path: Path) -> None:
    path.unlink(missing_ok=True)
    for parent in path.parents:
        if parent == arch.TESTS:
            break
        try:
            parent.rmdir()
        except OSError:
            break


class TestCheckTestFile:
    def test_clean_file_adds_no_violations(self) -> None:
        before = len(arch.violations)
        arch.check_test_file(arch.TESTS / "unit" / "domain" / "test_jobs.py")
        assert len(arch.violations) == before

    def test_flags_file_outside_layer_dirs(self) -> None:
        probe = _write_probe("unit/notalayer/test_probe_tmp.py", "X = 1\n")
        try:
            arch.check_test_file(probe)
        finally:
            _remove(probe)
        assert any("must live at tests/unit/" in v for v in arch.violations)

    def test_flags_upward_import_in_unit_domain(self) -> None:
        probe = _write_probe(
            "unit/domain/test_probe_tmp.py",
            "import job_tracker_api.services.jobs\n",
        )
        try:
            arch.check_test_file(probe)
        finally:
            _remove(probe)
        assert any("job_tracker_api.services" in v for v in arch.violations)


class TestCheckFile:
    def test_flags_layer_violation_in_real_tree(self) -> None:
        # A temporary file under src/ exercising check_file end-to-end.
        probe = arch.SRC / "domain" / "_arch_probe_tmp.py"
        probe.write_text("import sqlalchemy\n", encoding="utf-8")
        try:
            arch.check_file(probe)
        finally:
            probe.unlink()
        assert any("sqlalchemy" in v for v in arch.violations)

    def test_clean_file_adds_no_violations(self) -> None:
        before = len(arch.violations)
        arch.check_file(arch.SRC / "domain" / "jobs.py")
        assert len(arch.violations) == before


class TestRemainingBranches:
    def test_unit_helper_file_without_test_prefix_returns_early(self) -> None:
        probe = _write_probe("unit/domain/helper_probe_tmp.py", "X = 1\n")
        try:
            arch.check_test_file(probe)
        finally:
            _remove(probe)
        assert arch.violations == []

    def test_unit_layer_rejects_deep_or_non_py(self) -> None:
        path = arch.TESTS / "unit" / "domain" / "sub" / "x.py"
        assert _unit_layer(("unit", "domain", "sub", "x.py"), path) is None
        assert (
            _unit_layer(("unit", "domain", "x.txt"), arch.TESTS / "unit" / "domain" / "x.txt")
            is None
        )

    def test_flags_private_unit_module_import(self) -> None:
        probe = _write_probe(
            "unit/domain/test_probe_tmp.py",
            "import tests.unit.domain.test_jobs\n",
        )
        try:
            arch.check_test_file(probe)
        finally:
            _remove(probe)
        assert any("private unit module" in v for v in arch.violations)

    def test_support_file_rejects_non_domain_import(self) -> None:
        probe = _write_probe(
            "support/probe_helper_tmp.py",
            "import job_tracker_api.services.jobs\n",
        )
        try:
            arch.check_test_file(probe)
        finally:
            _remove(probe)
        assert any("tests.support may only import domain" in v for v in arch.violations)

    def test_support_file_allows_domain_import(self) -> None:
        probe = _write_probe(
            "support/probe_helper_tmp.py",
            "import job_tracker_api.domain.jobs\n",
        )
        try:
            arch.check_test_file(probe)
        finally:
            _remove(probe)
        assert arch.violations == []

    def test_main_clean_repo_returns_zero(self) -> None:
        assert arch.main() == 0

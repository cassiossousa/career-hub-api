"""Tests for scripts/check_architecture.py layer rules."""

from __future__ import annotations

import ast
import textwrap
from collections.abc import Iterator
from pathlib import Path

import pytest

from scripts import check_architecture as arch
from scripts import check_test_layout as layout
from scripts.check_architecture import (
    _check_api,
    _check_domain,
    _check_env_access,
    _check_services,
)


@pytest.fixture(autouse=True)
def _clean_violations() -> Iterator[None]:
    arch.violations.clear()
    layout.violations.clear()
    yield
    arch.violations.clear()
    layout.violations.clear()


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

"""Tests for scripts/architecture_ast.py import extraction."""

from __future__ import annotations

import ast
import textwrap

from scripts.architecture_ast import module_imports


def _imports(source: str) -> list[str]:
    return module_imports(ast.parse(textwrap.dedent(source)))


def test_collects_plain_and_from_imports() -> None:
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


def test_type_checking_imports_are_skipped() -> None:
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

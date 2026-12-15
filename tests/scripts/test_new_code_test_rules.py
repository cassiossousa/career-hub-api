"""Unit tests for ``scripts/check_new_code_tests.py`` (ADR 0043 mapping rules)."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts import check_new_code_tests as rules


def _write(root: Path, rel: str, source: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path


class TestIsTarget:
    def test_src_module_is_target(self) -> None:
        assert rules.is_target("src/job_tracker_api/domain/jobs.py") is True

    def test_script_is_target(self) -> None:
        assert rules.is_target("scripts/check_new_code_tests.py") is True

    @pytest.mark.parametrize(
        "rel",
        [
            "tests/scripts/test_x.py",
            "alembic/versions/0001_x.py",
            "docs/guide.md",
            ".github/workflows/ci.yml",
            "src/job_tracker_api/openapi.json",
            "pyproject.toml",
        ],
    )
    def test_exempt_paths(self, rel: str) -> None:
        assert rules.is_target(rel) is False

    def test_src_init_barrel_exempt(self, tmp_path: Path) -> None:
        rel = "src/job_tracker_api/api/routes/__init__.py"
        _write(
            tmp_path,
            rel,
            '"""Barrel."""\n\nfrom job_tracker_api.api.schemas.jobs import JobCreate\n\n'
            "__all__ = ['JobCreate']\n",
        )
        assert rules.is_target(rel, root=tmp_path) is False

    def test_src_init_with_logic_is_target(self, tmp_path: Path) -> None:
        rel = "src/job_tracker_api/api/routes/__init__.py"
        _write(tmp_path, rel, '"""Routes."""\n\ndef helper() -> int:\n    return 1\n')
        assert rules.is_target(rel, root=tmp_path) is True


class TestMapping:
    def test_script_maps_to_exact_test(self) -> None:
        changed = {"scripts/foo.py", "tests/scripts/test_foo.py"}
        assert rules.mapped_test_candidates("scripts/foo.py", changed) == [
            "tests/scripts/test_foo.py"
        ]

    def test_src_matches_substring_stem(self) -> None:
        changed = {"tests/unit/domain/test_jobs_extra.py"}
        assert rules.mapped_test_candidates("src/job_tracker_api/domain/jobs.py", changed) == [
            "tests/unit/domain/test_jobs_extra.py"
        ]

    def test_allowlist_covers_exact_and_prefix(self) -> None:
        assert rules.allowlist_covers("scripts/x.py", "scripts/x.py") is True
        assert rules.allowlist_covers("scripts/ops/", "scripts/ops/run.py") is True
        assert rules.allowlist_covers("scripts/ops", "scripts/ops_extra.py") is False

    def test_test_file_has_real_assertions(self, tmp_path: Path) -> None:
        good = _write(tmp_path, "test_good.py", "def test_x():\n    assert True\n")
        stub = _write(tmp_path, "test_stub.py", "def test_x():\n    pass\n")
        assert rules.test_file_has_real_assertions(good) is True
        assert rules.test_file_has_real_assertions(stub) is False

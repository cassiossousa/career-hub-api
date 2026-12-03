"""Tests for scripts/test_changed.py selection logic."""

from __future__ import annotations

from scripts import test_changed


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

"""Unit tests for job row mapping helpers: JSON requirements, patches, clauses."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import cast

import pytest
import sqlalchemy as sa

from job_tracker_api.domain.job_documents import JobDraft, JobPatch, Requirement
from job_tracker_api.domain.job_requirements import RequirementClassification
from job_tracker_api.domain.jobs import (
    JobArea,
    JobDiscardedFilter,
    JobFilter,
    JobFilterResult,
    JobLevel,
    JobSource,
    SalaryPeriod,
)
from job_tracker_api.infrastructure.models import JobModel
from job_tracker_api.infrastructure.repositories._job_rows import (
    _area_clauses,
    _level_clauses,
    _like_clause,
    apply_ingested_fields,
    apply_job_patch,
    categorical_clauses,
    requirements_from_json,
    requirements_to_json,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _render(clause: sa.ColumnElement[bool]) -> str:
    return str(clause.compile(compile_kwargs={"literal_binds": True}))


def _requirement() -> Requirement:
    return Requirement(
        text="Python 5+ years",
        classification=RequirementClassification.PROVEN,
        weight=8,
    )


def _draft() -> JobDraft:
    return JobDraft(
        source=JobSource.GUPY,
        area=JobArea.BACKEND,
        level=JobLevel.SENIOR,
        url="https://example.com/jobs/9",
        title="Backend Engineer",
        company="Acme",
        location="Remote",
        external_id="ext-9",
        contract_type="CLT",
        description="Build APIs",
        remote=True,
        salary_min=10000,
        salary_max=15000,
        currency="BRL",
        salary_period=SalaryPeriod.MONTHLY,
        posted_at=NOW,
        requirements=(_requirement(),),
        filter_result=JobFilterResult.PASSED,
        tags=("python", "backend"),
    )


def _model() -> JobModel:
    return JobModel(
        id=3,
        source="gupy",
        external_id="ext-3",
        url="https://example.com/jobs/3",
        title="Old title",
        company="OldCo",
        location="SP",
        area="backend",
        level="senior",
        contract_type="PJ",
        description="old desc",
        remote=False,
        salary_min=1,
        salary_max=2,
        currency="USD",
        salary_period="yearly",
        posted_at=NOW,
        last_seen_at=NOW,
        closed_at=None,
        requirements=[],
        filter_result="filtered",
        tags=["old"],
        created_at=NOW,
    )


class TestRequirementsToJson:
    def test_empty_tuple_gives_empty_list(self) -> None:
        assert requirements_to_json(()) == []

    def test_requirement_maps_all_fields(self) -> None:
        assert requirements_to_json((_requirement(),)) == [
            {"text": "Python 5+ years", "classification": "proven", "weight": 8}
        ]

    def test_multiple_requirements_keep_order(self) -> None:
        second = Requirement(text="SQL", classification=RequirementClassification.PARTIAL, weight=3)
        result = requirements_to_json((_requirement(), second))
        assert [item["text"] for item in result] == ["Python 5+ years", "SQL"]
        assert result[1]["classification"] == "partial"
        assert result[1]["weight"] == 3


class TestRequirementsFromJson:
    def test_empty_list_gives_empty_tuple(self) -> None:
        assert requirements_from_json([]) == ()

    def test_item_maps_all_fields(self) -> None:
        result = requirements_from_json(
            [{"text": "Go", "classification": "equivalent", "weight": 7}]
        )
        assert result == (
            Requirement(text="Go", classification=RequirementClassification.EQUIVALENT, weight=7),
        )

    def test_missing_weight_defaults_to_five(self) -> None:
        result = requirements_from_json([{"text": "Go", "classification": "proven"}])
        assert result[0].weight == 5

    def test_string_weight_is_coerced(self) -> None:
        result = requirements_from_json([{"text": "Go", "classification": "proven", "weight": "9"}])
        assert result[0].weight == 9

    def test_bool_weight_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="weight must be an integer"):
            requirements_from_json([{"text": "Go", "classification": "proven", "weight": True}])

    def test_non_numeric_weight_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="invalid literal"):
            requirements_from_json([{"text": "Go", "classification": "proven", "weight": "heavy"}])

    def test_round_trip_preserves_requirements(self) -> None:
        original = (_requirement(),)
        assert requirements_from_json(requirements_to_json(original)) == original


class TestApplyJobPatch:
    def test_none_fields_leave_model_untouched(self) -> None:
        model = _model()
        before = (model.title, model.salary_min, model.tags, model.area)
        apply_job_patch(model, JobPatch())
        assert (model.title, model.salary_min, model.tags, model.area) == before

    def test_text_scalars_are_applied(self) -> None:
        model = _model()
        apply_job_patch(
            model,
            JobPatch(title="New", company="NewCo", location="Berlin", contract_type="CLT"),
        )
        assert model.title == "New"
        assert model.company == "NewCo"
        assert model.location == "Berlin"
        assert model.contract_type == "CLT"

    def test_detail_scalars_are_applied(self) -> None:
        model = _model()
        apply_job_patch(
            model,
            JobPatch(description="new desc", currency="EUR", salary_period=SalaryPeriod.ANNUAL),
        )
        assert model.description == "new desc"
        assert model.currency == "EUR"
        assert model.salary_period == "annual"

    def test_value_fields_are_applied(self) -> None:
        model = _model()
        later = datetime(2026, 2, 1, tzinfo=UTC)
        apply_job_patch(
            model,
            JobPatch(remote=True, salary_min=5000, salary_max=9000, posted_at=later),
        )
        assert model.remote is True
        assert model.salary_min == 5000
        assert model.salary_max == 9000
        assert model.posted_at == later

    def test_relation_fields_are_applied(self) -> None:
        model = _model()
        apply_job_patch(
            model,
            JobPatch(
                area=JobArea.FRONTEND,
                level=JobLevel.JUNIOR,
                requirements=(_requirement(),),
                filter_result=JobFilterResult.FILTERED_AGE,
                tags=("react",),
            ),
        )
        assert model.area == "frontend"
        assert model.level == "junior"
        assert model.requirements == requirements_to_json((_requirement(),))
        assert model.filter_result == "filtered_age"
        assert model.tags == ["react"]


class TestApplyIngestedFields:
    def test_overwrites_every_scraper_field(self) -> None:
        model = _model()
        apply_ingested_fields(model, _draft())
        assert model.source == "gupy"
        assert model.external_id == "ext-9"
        assert model.url == "https://example.com/jobs/9"
        assert model.title == "Backend Engineer"
        assert model.company == "Acme"
        assert model.location == "Remote"
        assert model.area == "backend"
        assert model.level == "senior"
        assert model.contract_type == "CLT"
        assert model.description == "Build APIs"
        assert model.remote is True
        assert model.salary_min == 10000
        assert model.salary_max == 15000
        assert model.currency == "BRL"
        assert model.salary_period == "monthly"
        assert model.posted_at == NOW
        assert model.requirements == requirements_to_json((_requirement(),))
        assert model.filter_result == "passed"
        assert model.tags == ["backend", "python"]


class TestCategoricalClauses:
    @staticmethod
    def _in_values(clause: sa.ColumnElement[bool]) -> list[object]:
        params = clause.compile().params
        assert len(params) == 1
        (values,) = params.values()
        assert isinstance(values, list)
        return values

    def test_level_whitelist_produces_in_clause(self) -> None:
        clauses = _level_clauses(JobFilter(levels=(JobLevel.SENIOR, JobLevel.LEAD)))
        assert len(clauses) == 1
        assert "level" in str(clauses[0])
        assert self._in_values(clauses[0]) == ["senior", "lead"]

    def test_singular_level_overrides_whitelist(self) -> None:
        clauses = _level_clauses(
            JobFilter(level=JobLevel.JUNIOR, levels=(JobLevel.SENIOR, JobLevel.LEAD))
        )
        assert len(clauses) == 1
        assert self._in_values(clauses[0]) == ["junior"]

    def test_no_levels_produces_no_clause(self) -> None:
        assert _level_clauses(JobFilter()) == []

    def test_area_whitelist_and_singular_override(self) -> None:
        listed = _area_clauses(JobFilter(areas=(JobArea.BACKEND, JobArea.FRONTEND)))
        assert len(listed) == 1
        assert self._in_values(listed[0]) == ["backend", "frontend"]

        overridden = _area_clauses(JobFilter(area=JobArea.DATA, areas=(JobArea.BACKEND,)))
        assert len(overridden) == 1
        assert self._in_values(overridden[0]) == ["data"]

    def test_no_areas_produces_no_clause(self) -> None:
        assert _area_clauses(JobFilter()) == []

    def test_location_and_locations_each_add_a_like_clause(self) -> None:
        clauses = categorical_clauses(JobFilter(location="Remote", locations=("Berlin",)))
        assert len(clauses) == 2
        rendered = [_render(clause) for clause in clauses]
        assert any("%Remote%" in clause for clause in rendered)
        assert any("%Berlin%" in clause for clause in rendered)
        assert all("jobs.location" in clause for clause in rendered)

    def test_like_clause_escapes_wildcards(self) -> None:
        rendered = _render(_like_clause(JobModel.location, "100%_off"))
        assert "'%100\\%\\_off%'" in rendered
        assert "ESCAPE" in rendered

    def test_like_clause_is_case_insensitive_contains(self) -> None:
        rendered = _render(_like_clause(JobModel.location, "Berlin"))
        assert "lower(" in rendered
        assert "'%Berlin%'" in rendered


class TestJobFilterDiscardedCoercion:
    def test_string_discarded_is_coerced(self) -> None:
        assert JobFilter(discarded=cast(JobDiscardedFilter, "only")).discarded is (
            JobDiscardedFilter.ONLY
        )

    def test_invalid_discarded_raises(self) -> None:
        with pytest.raises(ValueError, match="not a valid"):
            JobFilter(discarded=cast(JobDiscardedFilter, "bogus"))

"""Unit tests for job repository model mapping and filter clauses."""

from __future__ import annotations

from datetime import UTC, datetime

from job_tracker_api.domain.job_documents import JobDraft
from job_tracker_api.domain.jobs import (
    JobArea,
    JobDiscardedFilter,
    JobFilter,
    JobFilterResult,
    JobLevel,
    JobSortOrder,
    JobSource,
    SalaryPeriod,
)
from job_tracker_api.domain.validation import JobId
from job_tracker_api.infrastructure.models import JobModel
from job_tracker_api.infrastructure.repositories.jobs.repo import (
    _new_model,
    _order_by,
    _to_domain,
    _where_clauses,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _draft() -> JobDraft:
    return JobDraft(
        source=JobSource.GUPY,
        area=JobArea.BACKEND,
        level=JobLevel.SENIOR,
        url="https://example.com/jobs/1",
        title="Backend Engineer",
        company="Acme",
        location="Remote",
        external_id="ext-1",
        salary_min=10000,
        salary_max=15000,
        currency="BRL",
        salary_period=SalaryPeriod.MONTHLY,
        posted_at=NOW,
        tags=("python",),
    )


def _model() -> JobModel:
    return JobModel(
        id=7,
        source="gupy",
        external_id="ext-1",
        url="https://example.com/jobs/1",
        title="Backend Engineer",
        company="Acme",
        location="Remote",
        area="backend",
        level="senior",
        contract_type=None,
        description="desc",
        remote=True,
        salary_min=10000,
        salary_max=15000,
        currency="BRL",
        salary_period="monthly",
        posted_at=NOW,
        last_seen_at=NOW,
        closed_at=None,
        requirements=[],
        filter_result="passed",
        tags=["python"],
        created_at=NOW,
    )


class TestNewModel:
    def test_draft_maps_to_model_fields(self) -> None:
        model = _new_model(_draft())
        assert model.source == "gupy"
        assert model.external_id == "ext-1"
        assert model.area == "backend"
        assert model.level == "senior"
        assert model.salary_period == "monthly"
        assert model.filter_result == "unevaluated"
        assert model.tags == ["python"]
        assert model.requirements == []


class TestToDomain:
    def test_model_maps_to_domain_job(self) -> None:
        job = _to_domain(_model())
        assert job.id == JobId(7)
        assert job.source is JobSource.GUPY
        assert job.area is JobArea.BACKEND
        assert job.level is JobLevel.SENIOR
        assert job.salary_period is SalaryPeriod.MONTHLY
        assert job.filter_result is JobFilterResult.PASSED
        assert job.tags == ("python",)
        assert job.remote is True

    def test_model_maps_annotation_fields(self) -> None:
        model = _model()
        model.is_favorite = True
        model.discarded_at = NOW
        job = _to_domain(model)
        assert job.is_favorite is True
        assert job.discarded_at == NOW


class TestWhereClauses:
    def test_empty_filter_produces_only_the_discarded_exclusion(self) -> None:
        clauses = _where_clauses(JobFilter())
        assert len(clauses) == 1
        assert "discarded_at IS NULL" in str(clauses[0])

    def test_scalar_filters_add_clauses(self) -> None:
        clauses = _where_clauses(
            JobFilter(source=JobSource.GUPY, remote_only=True, max_age_days=30, tag="python")
        )
        assert len(clauses) == 5

    def test_favorite_only_adds_clause(self) -> None:
        clauses = _where_clauses(JobFilter(favorite_only=True))
        assert len(clauses) == 2
        assert any("is_favorite" in str(c) for c in clauses)

    def test_discarded_only_adds_is_not_null_clause(self) -> None:
        clauses = _where_clauses(JobFilter(discarded=JobDiscardedFilter.ONLY))
        assert len(clauses) == 1
        assert "discarded_at IS NOT NULL" in str(clauses[0])

    def test_discarded_include_adds_no_clause(self) -> None:
        clauses = _where_clauses(JobFilter(discarded=JobDiscardedFilter.INCLUDE))
        assert clauses == []

    def test_order_by_is_posted_then_id(self) -> None:
        clauses = _order_by(JobSortOrder.POSTED_DESC)
        assert len(clauses) == 2
        assert "posted_at" in str(clauses[0])


class TestCategoricalClauses:
    def test_location_and_locations_add_like_clauses(self) -> None:
        from job_tracker_api.infrastructure.repositories._job_rows import categorical_clauses

        clauses = categorical_clauses(JobFilter(location="Remote", locations=("Berlin", "Lisbon")))
        assert len(clauses) == 3

    def test_no_location_constraints_adds_none(self) -> None:
        from job_tracker_api.infrastructure.repositories._job_rows import categorical_clauses

        assert categorical_clauses(JobFilter()) == []

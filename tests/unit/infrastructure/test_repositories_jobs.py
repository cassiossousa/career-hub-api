"""Unit tests for job repository model mapping and filter clauses."""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa

from job_tracker_api.domain.job_documents import (
    JobDraft,
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_repository import SeenSnapshot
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
    SqlAlchemyJobRepository,
    _new_model,
    _order_by,
    _to_domain,
    _where_clauses,
)
from job_tracker_api.infrastructure.repositories.jobs_close import (
    close_stale_jobs,
    close_unseen_jobs,
)
from tests.support.fakes.capturing_session import (
    capturing_session,
    compiled_statement,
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
        contract_type="CLT",
        description="Build things",
        remote=True,
        salary_min=10000,
        salary_max=15000,
        currency="BRL",
        salary_period=SalaryPeriod.MONTHLY,
        posted_at=NOW,
        requirements=(
            Requirement(text="Python", classification=RequirementClassification.PROVEN, weight=9),
        ),
        filter_result=JobFilterResult.PASSED,
        tags=("python", "api"),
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
        contract_type="CLT",
        description="desc",
        remote=True,
        salary_min=10000,
        salary_max=15000,
        currency="BRL",
        salary_period="monthly",
        posted_at=NOW,
        last_seen_at=NOW,
        closed_at=NOW,
        requirements=[{"text": "Go", "classification": "equivalent", "weight": 4}],
        filter_result="passed",
        tags=["python", "api"],
        created_at=NOW,
        is_favorite=True,
        discarded_at=None,
    )


class TestNewModel:
    def test_draft_maps_every_field_to_model(self) -> None:
        model = _new_model(_draft())
        assert model.source == "gupy"
        assert model.external_id == "ext-1"
        assert model.url == "https://example.com/jobs/1"
        assert model.title == "Backend Engineer"
        assert model.company == "Acme"
        assert model.location == "Remote"
        assert model.area == "backend"
        assert model.level == "senior"
        assert model.contract_type == "CLT"
        assert model.description == "Build things"
        assert model.remote is True
        assert model.salary_min == 10000
        assert model.salary_max == 15000
        assert model.currency == "BRL"
        assert model.salary_period == "monthly"
        assert model.posted_at == NOW
        assert model.filter_result == "passed"
        assert model.tags == ["api", "python"]
        assert model.requirements == [{"text": "Python", "classification": "proven", "weight": 9}]
        # Column defaults apply at flush; the transient model leaves them unset.
        assert model.is_favorite is None
        assert model.discarded_at is None


class TestToDomain:
    def test_model_maps_every_field_to_domain_job(self) -> None:
        job = _to_domain(_model())
        assert job.id == JobId(7)
        assert job.source is JobSource.GUPY
        assert job.external_id == "ext-1"
        assert job.url == "https://example.com/jobs/1"
        assert job.title == "Backend Engineer"
        assert job.company == "Acme"
        assert job.location == "Remote"
        assert job.area is JobArea.BACKEND
        assert job.level is JobLevel.SENIOR
        assert job.contract_type == "CLT"
        assert job.description == "desc"
        assert job.remote is True
        assert job.salary_min == 10000
        assert job.salary_max == 15000
        assert job.currency == "BRL"
        assert job.salary_period is SalaryPeriod.MONTHLY
        assert job.posted_at == NOW
        assert job.last_seen_at == NOW
        assert job.closed_at == NOW
        assert job.created_at == NOW
        assert job.filter_result is JobFilterResult.PASSED
        assert job.tags == ("python", "api")
        assert job.requirements == (
            Requirement(
                text="Go",
                classification=RequirementClassification.EQUIVALENT,
                weight=4,
            ),
        )
        assert job.is_favorite is True
        assert job.discarded_at is None

    def test_model_maps_null_collections_and_scalars(self) -> None:
        model = _model()
        model.external_id = None
        model.contract_type = None
        model.posted_at = None
        job = _to_domain(model)
        assert job.external_id is None
        assert job.contract_type is None
        assert job.posted_at is None

    def test_model_maps_annotation_fields(self) -> None:
        model = _model()
        model.is_favorite = True
        model.discarded_at = NOW
        job = _to_domain(model)
        assert job.is_favorite is True
        assert job.discarded_at == NOW


class TestWhereClauses:
    @staticmethod
    def _params(clause: sa.ColumnElement[bool]) -> dict[str, object]:
        params: dict[str, object] = clause.compile().params
        return params

    def test_empty_filter_produces_only_the_discarded_exclusion(self) -> None:
        clauses = _where_clauses(JobFilter())
        assert len(clauses) == 1
        assert "discarded_at IS NULL" in str(clauses[0])

    def test_source_filter_binds_enum_value(self) -> None:
        clauses = _where_clauses(JobFilter(source=JobSource.GUPY))
        assert len(clauses) == 2
        assert "source" in str(clauses[0])
        assert "gupy" in self._params(clauses[0]).values()

    def test_remote_only_true_adds_clause(self) -> None:
        clauses = _where_clauses(JobFilter(remote_only=True))
        assert len(clauses) == 2
        assert "remote IS true" in str(clauses[0])
        assert "discarded_at IS NULL" in str(clauses[1])

    def test_remote_only_false_and_none_add_no_clause(self) -> None:
        for value in (False, None):
            clauses = _where_clauses(JobFilter(remote_only=value))
            assert len(clauses) == 1
            assert "remote" not in str(clauses[0])

    def test_max_age_days_bounds_posted_at_to_utc_cutoff(self) -> None:
        clauses = _where_clauses(JobFilter(max_age_days=30))
        assert len(clauses) == 2
        rendered = str(clauses[0])
        assert "posted_at" in rendered
        (cutoff,) = self._params(clauses[0]).values()
        assert isinstance(cutoff, datetime)
        assert cutoff.tzinfo is UTC
        assert abs((datetime.now(UTC) - cutoff).days - 30) <= 1

    def test_tag_filter_binds_tag_value(self) -> None:
        clauses = _where_clauses(JobFilter(tag="python"))
        assert len(clauses) == 2
        assert "tags" in str(clauses[0])
        assert "python" in str(self._params(clauses[0]))

    def test_scalar_filters_add_clauses(self) -> None:
        clauses = _where_clauses(
            JobFilter(source=JobSource.GUPY, remote_only=True, max_age_days=30, tag="python")
        )
        assert len(clauses) == 5

    def test_favorite_only_adds_clause(self) -> None:
        clauses = _where_clauses(JobFilter(favorite_only=True))
        assert len(clauses) == 2
        assert "is_favorite IS true" in str(clauses[0])
        assert "discarded_at IS NULL" in str(clauses[1])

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
        assert "DESC" in str(clauses[0])
        assert "id" in str(clauses[1])
        assert "DESC" in str(clauses[1])


class TestCloseStale:
    def test_repository_delegates_to_stale_update(self) -> None:
        session, inner = capturing_session()
        repo = SqlAlchemyJobRepository(session)
        closed = repo.close_stale(
            source=JobSource.GUPY,
            closed_at=NOW,
            seen_before=datetime(2025, 12, 1, tzinfo=UTC),
        )
        assert closed == 0
        sql, params = compiled_statement(inner)
        assert "UPDATE jobs" in sql
        assert "jobs.last_seen_at <" in sql
        assert NOW in params.values()


class TestCategoricalClauses:
    def test_location_and_locations_add_like_clauses(self) -> None:
        from job_tracker_api.infrastructure.repositories._job_rows import categorical_clauses

        clauses = categorical_clauses(JobFilter(location="Remote", locations=("Berlin", "Lisbon")))
        assert len(clauses) == 3

    def test_no_location_constraints_adds_none(self) -> None:
        from job_tracker_api.infrastructure.repositories._job_rows import categorical_clauses

        assert categorical_clauses(JobFilter()) == []


SEEN_BEFORE = datetime(2025, 12, 1, tzinfo=UTC)
CLOSED_AT = datetime(2026, 1, 2, tzinfo=UTC)


class TestCloseStaleJobs:
    """Statement shape for ``close_stale_jobs`` (real-DB: test_ingestion)."""

    def test_marks_only_same_source_stale_open_rows(self) -> None:
        session, inner = capturing_session()
        closed = close_stale_jobs(
            session,
            source=JobSource.GUPY,
            closed_at=CLOSED_AT,
            seen_before=SEEN_BEFORE,
        )
        assert closed == 0
        sql, params = compiled_statement(inner)
        assert "UPDATE jobs" in sql
        assert "jobs.source =" in sql
        assert "gupy" in params.values()
        # Manual/never-ingested rows (last_seen_at NULL) must survive.
        assert "jobs.last_seen_at IS NOT NULL" in sql
        # Already-closed rows are not re-stamped.
        assert "jobs.closed_at IS NULL" in sql
        # Only rows unseen since the cutoff expire.
        assert "jobs.last_seen_at <" in sql
        assert SEEN_BEFORE in params.values()
        assert CLOSED_AT in params.values()


class TestCloseUnseenJobs:
    """Statement shape for ``close_unseen_jobs`` shields."""

    def test_shields_refreshed_ids_and_still_listed_urls(self) -> None:
        session, inner = capturing_session()
        close_unseen_jobs(
            session,
            source=JobSource.REMOTE,
            closed_at=CLOSED_AT,
            seen=SeenSnapshot(
                refreshed_ids=(JobId(7),),
                seen_urls=("https://example.com/j/1",),
                seen_external_ids=("ext-9",),
            ),
        )
        sql, params = compiled_statement(inner)
        assert "jobs.id NOT IN" in sql
        assert [7] in params.values()
        assert "jobs.url IN" in sql
        assert ["https://example.com/j/1"] in params.values()
        # external_id shield must not match NULL external_ids.
        assert "jobs.external_id IS NOT NULL" in sql
        assert ["ext-9"] in params.values()

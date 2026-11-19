"""JobService tests with in-memory fake repositories (state assertions)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from job_tracker_api.domain.jobs import (
    JobArea,
    JobFilter,
    JobLevel,
    JobPatch,
    JobSource,
)
from job_tracker_api.domain.portfolio import PortfolioFilters
from job_tracker_api.domain.validation import (
    DuplicateJobError,
    JobId,
    JobNotFoundError,
)
from job_tracker_api.services.jobs import JobService
from tests.support.fakes import (
    FakeJobRepository,
    FakePortfolioRepository,
    job,
    job_draft,
    portfolio,
)


class TestJobService:
    def test_list_jobs_without_preset(self) -> None:
        repo = FakeJobRepository([job(1), job(2)])
        service = JobService(repo, FakePortfolioRepository())
        jobs, total = service.list_jobs(filters=JobFilter(), limit=50, offset=0)
        assert total == 2
        assert len(jobs) == 2

    def test_preset_profile_merges_portfolio_filters(self) -> None:
        portfolio_filters = portfolio(
            PortfolioFilters(
                levels=(JobLevel.SENIOR,),
                areas=(JobArea.FRONTEND,),
                locations=("Salvador",),
                remote_only=True,
            )
        )
        repo = FakeJobRepository([job(1)])
        service = JobService(repo, FakePortfolioRepository(portfolio_filters))
        service.list_jobs(filters=JobFilter(), limit=50, offset=0, preset="profile")
        merged = repo.list_calls[0]
        assert merged.levels == (JobLevel.SENIOR,)
        assert merged.areas == (JobArea.FRONTEND,)
        assert merged.locations == ("Salvador",)
        assert merged.remote_only is True

    def test_preset_does_not_override_explicit_params(self) -> None:
        portfolio_filters = portfolio(PortfolioFilters(levels=(JobLevel.SENIOR,)))
        repo = FakeJobRepository([job(1)])
        service = JobService(repo, FakePortfolioRepository(portfolio_filters))
        service.list_jobs(
            filters=JobFilter(level=JobLevel.JUNIOR),
            limit=50,
            offset=0,
            preset="profile",
        )
        assert repo.list_calls[0].level is JobLevel.JUNIOR
        assert repo.list_calls[0].levels == ()

    def test_preset_without_portfolio_is_noop(self) -> None:
        repo = FakeJobRepository([job(1)])
        service = JobService(repo, FakePortfolioRepository(None))
        jobs, _ = service.list_jobs(filters=JobFilter(), limit=50, offset=0, preset="profile")
        assert len(jobs) == 1

    def test_preset_unknown_value_ignored(self) -> None:
        repo = FakeJobRepository([job(1)])
        service = JobService(repo, FakePortfolioRepository(portfolio()))
        jobs, _ = service.list_jobs(filters=JobFilter(), limit=50, offset=0, preset="other")
        assert len(jobs) == 1
        assert repo.list_calls[0].levels == ()

    def test_get_job(self) -> None:
        repo = FakeJobRepository([job(1)])
        service = JobService(repo, FakePortfolioRepository())
        assert service.get_job(JobId(1)).id == JobId(1)
        with pytest.raises(JobNotFoundError):
            service.get_job(JobId(999))

    def test_create_job_dedup_conflict(self) -> None:
        repo = FakeJobRepository([replace(job(1), url="https://example.com/dup")])
        service = JobService(repo, FakePortfolioRepository())
        with pytest.raises(DuplicateJobError):
            service.create_job(replace(job_draft(), url="https://example.com/dup"))

    def test_create_job_dedup_by_source_external_id(self) -> None:
        repo = FakeJobRepository(
            [replace(job(1), source=JobSource.GUPY, external_id="g1", url="https://a")]
        )
        service = JobService(repo, FakePortfolioRepository())
        with pytest.raises(DuplicateJobError):
            service.create_job(
                replace(
                    job_draft(), source=JobSource.GUPY, external_id="g1", url="https://different"
                )
            )
        created = service.create_job(
            replace(job_draft(), source=JobSource.SOLIDES, external_id="g1", url="https://b")
        )
        assert created.url == "https://b"

    def test_update_job(self) -> None:
        repo = FakeJobRepository([job(1)])
        service = JobService(repo, FakePortfolioRepository())
        updated = service.update_job(JobId(1), JobPatch(title="Renamed"))
        assert updated.title == "Renamed"
        with pytest.raises(JobNotFoundError):
            service.update_job(JobId(42), JobPatch(title="x"))

    def test_stats_delegates(self) -> None:
        service = JobService(FakeJobRepository([job(1)]), FakePortfolioRepository())
        stats = service.stats()
        assert stats.total == 1

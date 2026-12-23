"""Ingestion closure tests: filter reevaluation and job close/reopen."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from job_tracker_api.domain.job_types import JobFilterResult, JobLevel, JobSource
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.portfolio_filters import PortfolioFilters
from job_tracker_api.services.ingestion import IngestionDeps, IngestionService
from tests.support.fakes import FakeJobRepository, FakePortfolioRepository
from tests.support.fakes.builders import job, portfolio
from tests.support.ingestion_stubs import (
    StubFetcher,
    ingested_item,
)

from .ingestion_helpers import build_ingestion_service


def _seen_job(
    job_id: int,
    source: JobSource,
    *,
    days_ago: float | None,
    url: str | None = None,
) -> Job:
    seen_at = None if days_ago is None else datetime.now(UTC) - timedelta(days=days_ago)
    return replace(
        job(job_id),
        source=source,
        url=url or f"https://example.com/stale{job_id}",
        last_seen_at=seen_at,
    )


def test_reevaluate_filters_updates_stale_jobs() -> None:
    jobs = FakeJobRepository([job(1)])
    filters = PortfolioFilters(levels=(JobLevel.SENIOR,))
    service, _, _ = build_ingestion_service({}, jobs=jobs, filters=filters)
    evaluated, truncated = service.reevaluate_filters(source=None)
    assert evaluated == 1
    assert truncated is False
    assert jobs.jobs[0].filter_result is JobFilterResult.FILTERED_LEVEL


def test_reevaluate_filters_counts_all_pages_within_cap() -> None:
    jobs = FakeJobRepository([job(i) for i in range(1, 4)])
    service, _, _ = build_ingestion_service({}, jobs=jobs)
    evaluated, truncated = service.reevaluate_filters(source=None)
    assert evaluated == 3
    assert truncated is False


def test_full_enumeration_closes_jobs_missing_from_listing() -> None:
    fetcher = StubFetcher(
        JobSource.REMOTE,
        (ingested_item(), ingested_item("https://remoteok.com/j/2", external_id="ext-2")),
        full_enumeration=True,
    )
    service, _, jobs = build_ingestion_service({JobSource.REMOTE: fetcher})
    service.run_source(JobSource.REMOTE)
    assert all(j.closed_at is None for j in jobs.jobs)

    fetcher.items = (ingested_item(),)
    service.run_source(JobSource.REMOTE)
    by_url = {j.url: j for j in jobs.jobs}
    assert by_url["https://remoteok.com/j/1"].closed_at is None
    assert by_url["https://remoteok.com/j/2"].closed_at is not None


def test_partial_enumeration_never_closes() -> None:
    fetcher = StubFetcher(
        JobSource.REMOTE,
        (ingested_item(), ingested_item("https://remoteok.com/j/2", external_id="ext-2")),
    )
    service, _, jobs = build_ingestion_service({JobSource.REMOTE: fetcher})
    service.run_source(JobSource.REMOTE)
    fetcher.items = ()
    service.run_source(JobSource.REMOTE)
    assert all(j.closed_at is None for j in jobs.jobs)


def test_reappearing_job_reopens() -> None:
    fetcher = StubFetcher(
        JobSource.REMOTE,
        (ingested_item(), ingested_item("https://remoteok.com/j/2", external_id="ext-2")),
        full_enumeration=True,
    )
    service, _, jobs = build_ingestion_service({JobSource.REMOTE: fetcher})
    service.run_source(JobSource.REMOTE)
    fetcher.items = ()
    service.run_source(JobSource.REMOTE)
    assert jobs.jobs[1].closed_at is not None

    fetcher.items = (ingested_item("https://remoteok.com/j/2", external_id="ext-2"),)
    service.run_source(JobSource.REMOTE)
    by_url = {j.url: j for j in jobs.jobs}
    assert by_url["https://remoteok.com/j/1"].closed_at is not None
    assert by_url["https://remoteok.com/j/2"].closed_at is None


def test_invalid_item_still_counts_as_listed() -> None:
    # A posting that was persisted while valid can later fail validation
    # (e.g. salary fields regress). It is still listed, so it must not
    # be marked closed — seen_urls/seen_external_ids shield it.
    good = ingested_item("https://remoteok.com/j/1", external_id="ext-1")
    fetcher = StubFetcher(JobSource.REMOTE, (good,), full_enumeration=True)
    service, _, jobs = build_ingestion_service({JobSource.REMOTE: fetcher})
    service.run_source(JobSource.REMOTE)

    bad = ingested_item(
        "https://remoteok.com/j/1", external_id="ext-1", salary_min=500, salary_max=100
    )
    fetcher.items = (bad,)
    service.run_source(JobSource.REMOTE)
    assert jobs.jobs[0].closed_at is None
    assert jobs.jobs[0].last_seen_at is not None


def test_failed_run_never_closes() -> None:
    fetcher = StubFetcher(JobSource.REMOTE, (ingested_item(),), full_enumeration=True)
    service, _, jobs = build_ingestion_service({JobSource.REMOTE: fetcher})
    service.run_source(JobSource.REMOTE)
    fetcher.error = RuntimeError("boom")
    fetcher.items = ()
    service.run_source(JobSource.REMOTE)
    assert jobs.jobs[0].closed_at is None


def test_stale_job_closes_after_successful_partial_run() -> None:
    # Partial feeds cannot prove absence, but a posting unseen for longer
    # than the stale window is expired anyway.
    jobs = FakeJobRepository(
        [
            _seen_job(1, JobSource.REMOTE, days_ago=40),
            _seen_job(2, JobSource.REMOTE, days_ago=1),
        ]
    )
    fetcher = StubFetcher(JobSource.REMOTE, (ingested_item("https://remoteok.com/j/new"),))
    service, _, _ = build_ingestion_service({JobSource.REMOTE: fetcher}, jobs=jobs)
    service.run_source(JobSource.REMOTE)
    assert jobs.jobs[0].closed_at is not None
    assert jobs.jobs[1].closed_at is None


def test_stale_expiry_is_scoped_to_the_run_source() -> None:
    jobs = FakeJobRepository(
        [
            _seen_job(1, JobSource.REMOTE, days_ago=40),
            _seen_job(2, JobSource.GUPY, days_ago=40),
        ]
    )
    fetcher = StubFetcher(JobSource.REMOTE, ())
    service, _, _ = build_ingestion_service({JobSource.REMOTE: fetcher}, jobs=jobs)
    service.run_source(JobSource.REMOTE)
    assert jobs.jobs[0].closed_at is not None
    assert jobs.jobs[1].closed_at is None


def test_stale_expiry_never_touches_unseen_or_other_source_rows() -> None:
    jobs = FakeJobRepository(
        [
            # Ingested-source row that was never seen by a fetcher.
            _seen_job(1, JobSource.REMOTE, days_ago=None),
            # Manual jobs are never auto-closed even when old.
            _seen_job(2, JobSource.MANUAL, days_ago=400),
        ]
    )
    fetcher = StubFetcher(JobSource.REMOTE, ())
    service, _, _ = build_ingestion_service({JobSource.REMOTE: fetcher}, jobs=jobs)
    service.run_source(JobSource.REMOTE)
    assert all(j.closed_at is None for j in jobs.jobs)


def test_stale_expiry_disabled_when_window_nonpositive() -> None:
    jobs = FakeJobRepository([_seen_job(1, JobSource.REMOTE, days_ago=400)])
    fetcher = StubFetcher(JobSource.REMOTE, ())
    _, runs, job_repo = build_ingestion_service({JobSource.REMOTE: fetcher}, jobs=jobs)
    service = IngestionService(
        IngestionDeps(
            jobs=job_repo,
            runs=runs,
            portfolio=FakePortfolioRepository(portfolio()),
            fetchers={JobSource.REMOTE: fetcher},
            stale_after_days=0,
        )
    )
    service.run_source(JobSource.REMOTE)
    assert jobs.jobs[0].closed_at is None


def test_failed_run_never_stale_closes() -> None:
    jobs = FakeJobRepository([_seen_job(1, JobSource.REMOTE, days_ago=40)])
    fetcher = StubFetcher(JobSource.REMOTE, (), error=RuntimeError("boom"))
    service, _, _ = build_ingestion_service({JobSource.REMOTE: fetcher}, jobs=jobs)
    service.run_source(JobSource.REMOTE)
    assert jobs.jobs[0].closed_at is None

"""Ingestion closure tests: filter reevaluation and job close/reopen."""

from __future__ import annotations

from job_tracker_api.domain.job_types import JobFilterResult, JobLevel, JobSource
from job_tracker_api.domain.portfolio_filters import PortfolioFilters
from tests.support.fakes import FakeJobRepository
from tests.support.fakes.builders import job
from tests.support.ingestion_stubs import (
    StubFetcher,
    ingested_item,
)

from .ingestion_helpers import build_ingestion_service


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

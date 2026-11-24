"""Service tests for the ingestion pipeline."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.ingestion import (
    IngestionRunNotFoundError,
    IngestionRunStatus,
    IngestionUnsupportedError,
)
from job_tracker_api.domain.job_types import JobArea, JobFilterResult, JobLevel, JobSource
from job_tracker_api.domain.portfolio_filters import PortfolioFilters
from job_tracker_api.domain.validation import IngestionRunId
from job_tracker_api.services.ingestion import IngestionService
from tests.support.fakes import (
    FakeIngestionRunRepository,
    FakeJobRepository,
    FakePortfolioRepository,
)
from tests.support.fakes.builders import job, portfolio
from tests.support.ingestion_stubs import (
    StubFetcher,
    ingested_item,
)


def build_ingestion_service(
    fetchers: dict[JobSource, StubFetcher],
    jobs: FakeJobRepository | None = None,
    filters: PortfolioFilters | None = None,
) -> tuple[IngestionService, FakeIngestionRunRepository, FakeJobRepository]:
    job_repo = jobs or FakeJobRepository()
    runs = FakeIngestionRunRepository()
    portfolio_repo = FakePortfolioRepository(portfolio(filters=filters))
    service = IngestionService(job_repo, runs, portfolio_repo, fetchers)
    return service, runs, job_repo


def test_run_source_success_inserts_and_records() -> None:
    service, runs, jobs = build_ingestion_service(
        {
            JobSource.REMOTE: StubFetcher(
                JobSource.REMOTE,
                (ingested_item(), ingested_item("https://remoteok.com/j/2", external_id="ext-2")),
            )
        }
    )
    run = service.run_source(JobSource.REMOTE)
    assert run.status is IngestionRunStatus.SUCCEEDED
    assert (run.fetched, run.inserted, run.updated, run.failed) == (2, 2, 0, 0)
    assert len(jobs.jobs) == 2
    assert len(runs.runs) == 1


def test_run_source_dedup_updates_on_second_run() -> None:
    fetcher = StubFetcher(JobSource.REMOTE, (ingested_item(),))
    service, _, jobs = build_ingestion_service({JobSource.REMOTE: fetcher})
    service.run_source(JobSource.REMOTE)
    run = service.run_source(JobSource.REMOTE)
    assert run.status is IngestionRunStatus.SUCCEEDED
    assert (run.inserted, run.updated) == (0, 1)
    assert len(jobs.jobs) == 1
    assert jobs.jobs[0].last_seen_at is not None


def test_run_source_unsupported_records_failed() -> None:
    service, runs, _ = build_ingestion_service(
        {
            JobSource.GUPY: StubFetcher(
                JobSource.GUPY, error=IngestionUnsupportedError("gupy: no feed")
            )
        }
    )
    run = service.run_source(JobSource.GUPY)
    assert run.status is IngestionRunStatus.FAILED
    assert run.error is not None
    assert "no feed" in run.error
    assert len(runs.runs) == 1


def test_run_source_fetch_error_records_failed() -> None:
    service, _, _ = build_ingestion_service(
        {JobSource.REMOTE: StubFetcher(JobSource.REMOTE, error=RuntimeError("boom"))}
    )
    run = service.run_source(JobSource.REMOTE)
    assert run.status is IngestionRunStatus.FAILED
    assert run.error == "boom"


def test_run_source_without_fetcher_records_failed() -> None:
    service, _, _ = build_ingestion_service({})
    run = service.run_source(JobSource.REMOTE)
    assert run.status is IngestionRunStatus.FAILED
    assert run.error is not None
    assert "no fetcher" in run.error


def test_run_source_invalid_item_yields_partial() -> None:
    bad = ingested_item("https://remoteok.com/j/bad", salary_min=500, salary_max=100)
    service, _, _ = build_ingestion_service(
        {JobSource.REMOTE: StubFetcher(JobSource.REMOTE, (ingested_item(), bad))}
    )
    run = service.run_source(JobSource.REMOTE)
    assert run.status is IngestionRunStatus.PARTIAL
    assert (run.fetched, run.inserted, run.failed) == (2, 1, 1)
    assert run.error is not None


def test_ingested_jobs_get_filter_result_from_portfolio() -> None:
    filters = PortfolioFilters(levels=(JobLevel.JUNIOR,))
    service, _, jobs = build_ingestion_service(
        {
            JobSource.REMOTE: StubFetcher(
                JobSource.REMOTE,
                (ingested_item(level=JobLevel.SENIOR, area=JobArea.BACKEND),),
            )
        },
        filters=filters,
    )
    service.run_source(JobSource.REMOTE)
    assert jobs.jobs[0].filter_result is JobFilterResult.FILTERED_LEVEL


def test_ingested_job_without_area_is_classified_from_text() -> None:
    service, _, jobs = build_ingestion_service(
        {
            JobSource.REMOTE: StubFetcher(
                JobSource.REMOTE,
                (
                    ingested_item(title="Engenheiro de Dados"),
                    ingested_item(
                        "https://remoteok.com/j/2",
                        external_id="ext-2",
                        title="Vendedor Interno",
                    ),
                    ingested_item(
                        "https://remoteok.com/j/3",
                        external_id="ext-3",
                        title="Tech Lead",
                        area=JobArea.BACKEND,
                    ),
                ),
            )
        }
    )
    service.run_source(JobSource.REMOTE)
    by_url = {j.url: j for j in jobs.jobs}
    # Title keywords classify; an explicit parser area always wins.
    assert by_url["https://remoteok.com/j/1"].area is JobArea.DATA
    assert by_url["https://remoteok.com/j/2"].area is JobArea.OTHER
    assert by_url["https://remoteok.com/j/3"].area is JobArea.BACKEND


def test_run_all_skips_manual_and_other() -> None:
    service, _, _ = build_ingestion_service(
        {JobSource.REMOTE: StubFetcher(JobSource.REMOTE, (ingested_item(),))}
    )
    runs_out = service.run_all()
    sources = {r.source for r in runs_out}
    assert JobSource.MANUAL not in sources
    assert JobSource.OTHER not in sources
    assert JobSource.REMOTE in sources
    remote_run = next(r for r in runs_out if r.source is JobSource.REMOTE)
    assert remote_run.status is IngestionRunStatus.SUCCEEDED
    # Sources without registered fetchers record honest failures.
    assert all(
        r.status is IngestionRunStatus.FAILED for r in runs_out if r.source is not JobSource.REMOTE
    )


def test_run_all_invokes_on_run_after_each_source() -> None:
    service, _, _ = build_ingestion_service(
        {JobSource.REMOTE: StubFetcher(JobSource.REMOTE, (ingested_item(),))}
    )
    checkpoints: list[JobSource] = []
    runs_out = service.run_all(on_run=lambda run: checkpoints.append(run.source))
    assert checkpoints == [run.source for run in runs_out]
    assert JobSource.MANUAL not in checkpoints
    assert JobSource.OTHER not in checkpoints


def test_list_and_get_runs() -> None:
    service, _, _ = build_ingestion_service(
        {JobSource.REMOTE: StubFetcher(JobSource.REMOTE, (ingested_item(),))}
    )
    service.run_source(JobSource.REMOTE)
    service.run_source(JobSource.GUPY)
    runs, total = service.list_runs(limit=10, offset=0)
    assert total == 2
    assert len(runs) == 2
    newest = service.get_run(runs[0].id)
    assert newest.source is JobSource.GUPY


def test_get_run_missing_raises() -> None:
    service, _, _ = build_ingestion_service({})
    with pytest.raises(IngestionRunNotFoundError):
        service.get_run(IngestionRunId(999))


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

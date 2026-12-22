"""Service tests for the ingestion pipeline."""

from __future__ import annotations

from dataclasses import replace

import pytest

from job_tracker_api.domain.ingestion import (
    IngestionRunNotFoundError,
    IngestionRunStatus,
    IngestionUnsupportedError,
)
from job_tracker_api.domain.job_types import JobArea, JobFilterResult, JobLevel, JobSource
from job_tracker_api.domain.portfolio_filters import PortfolioFilters
from job_tracker_api.domain.validation import IngestionRunId
from tests.support.ingestion_stubs import (
    StubFetcher,
    ingested_item,
)

from .ingestion_helpers import build_ingestion_service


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


def test_ingested_job_requirements_extracted_from_description() -> None:
    item = replace(
        ingested_item(),
        description=(
            "Sobre nós\nSomos otimos.\n\nRequisitos\n- Python 3.11+\n"
            "- Experiência com FastAPI\n\nBenefícios\n- VR\n"
        ),
    )
    service, _, jobs = build_ingestion_service(
        {JobSource.REMOTE: StubFetcher(JobSource.REMOTE, (item,))}
    )
    service.run_source(JobSource.REMOTE)
    requirements = jobs.jobs[0].requirements
    assert [r.text for r in requirements] == [
        "Python 3.11+",
        "Experiência com FastAPI",
    ]
    assert all(r.weight == 7 for r in requirements)


def test_run_all_skips_manual_other_and_unregistered() -> None:
    service, runs, _ = build_ingestion_service(
        {JobSource.REMOTE: StubFetcher(JobSource.REMOTE, (ingested_item(),))}
    )
    runs_out = service.run_all()
    sources = {r.source for r in runs_out}
    # Only registered fetchers run: manual/other are not feeds and sources
    # without a fetcher (e.g. disabled via INGESTION_SOURCES) are skipped
    # silently instead of recording failed runs every cycle.
    assert sources == {JobSource.REMOTE}
    remote_run = next(r for r in runs_out if r.source is JobSource.REMOTE)
    assert remote_run.status is IngestionRunStatus.SUCCEEDED
    assert len(runs.runs) == 1


def test_run_all_records_failure_for_registered_unsupported() -> None:
    service, _, _ = build_ingestion_service(
        {
            JobSource.REMOTE: StubFetcher(JobSource.REMOTE, (ingested_item(),)),
            JobSource.SINE_BAHIA: StubFetcher(
                JobSource.SINE_BAHIA, error=IngestionUnsupportedError("no feed")
            ),
        }
    )
    runs_out = service.run_all()
    sine_run = next(r for r in runs_out if r.source is JobSource.SINE_BAHIA)
    assert sine_run.status is IngestionRunStatus.FAILED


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

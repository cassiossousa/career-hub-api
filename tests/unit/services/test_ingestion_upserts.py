"""Unit tests for the ingestion upsert pipeline (services/ingestion_upserts)."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.job_requirements import Requirement
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.domain.portfolio_filters import PortfolioFilters
from job_tracker_api.services.ingestion_upserts import JobUpserter
from tests.support.fakes.job_repository import FakeJobRepository
from tests.support.ingestion_stubs import ingested_item


class _Extractor:
    """RequirementExtractor stub: always succeeds with no requirements."""

    def extract(self, *, title: str, description: str) -> tuple[Requirement, ...] | None:
        return ()


def _upserter(
    jobs: FakeJobRepository | None = None,
    extractor: _Extractor | None = None,
) -> tuple[JobUpserter, FakeJobRepository]:
    repo = jobs if jobs is not None else FakeJobRepository()
    return JobUpserter(repo, extractor), repo


def test_upsert_all_inserts_valid_items() -> None:
    upserter, repo = _upserter()
    results, failed = upserter.upsert_all(
        JobSource.REMOTE,
        (ingested_item(), ingested_item("https://remoteok.com/j/2", external_id="ext-2")),
        PortfolioFilters(),
    )
    assert failed == 0
    assert len(results) == 2
    assert all(created for _id, created, _c in results)
    assert len(repo.jobs) == 2


def test_upsert_all_counts_validation_failures() -> None:
    upserter, repo = _upserter()
    bad = ingested_item("https://remoteok.com/j/bad", salary_min=500, salary_max=100)
    results, failed = upserter.upsert_all(
        JobSource.REMOTE, (ingested_item(), bad), PortfolioFilters()
    )
    assert failed == 1
    assert len(results) == 1
    assert len(repo.jobs) == 1


def test_upsert_all_is_deterministic_on_rerun() -> None:
    upserter, repo = _upserter()
    items = (ingested_item(),)
    upserter.upsert_all(JobSource.REMOTE, items, PortfolioFilters())
    results, failed = upserter.upsert_all(JobSource.REMOTE, items, PortfolioFilters())
    assert failed == 0
    assert results[0][1] is False  # updated, not created
    assert len(repo.jobs) == 1


def test_close_unseen_closes_stale_same_source_jobs() -> None:
    upserter, repo = _upserter()
    upserter.upsert_all(JobSource.REMOTE, (ingested_item(),), PortfolioFilters())
    upserter.close_unseen(JobSource.REMOTE, (), [])
    assert repo.jobs[0].closed_at is not None


def test_close_unseen_keeps_seen_jobs_open() -> None:
    upserter, repo = _upserter()
    item = ingested_item()
    results, _ = upserter.upsert_all(JobSource.REMOTE, (item,), PortfolioFilters())
    upserter.close_unseen(JobSource.REMOTE, (item,), results)
    assert repo.jobs[0].closed_at is None


def test_enrich_candidate_returned_for_long_description() -> None:
    upserter, _ = _upserter(extractor=_Extractor())
    item = replace(ingested_item(), description="x" * 450)
    results, failed = upserter.upsert_all(JobSource.REMOTE, (item,), PortfolioFilters())
    assert failed == 0
    _job_id, _created, candidate = results[0]
    assert candidate is not None
    assert candidate[1] == item.title


def test_enrich_candidate_skipped_without_extractor_or_short_text() -> None:
    upserter, _ = _upserter()
    item = replace(ingested_item(), description="x" * 450)
    (result,) = upserter.upsert_all(JobSource.REMOTE, (item,), PortfolioFilters())[0]
    assert result[2] is None

    upserter_llm, _ = _upserter(extractor=_Extractor())
    short = ingested_item()
    (short_result,) = upserter_llm.upsert_all(JobSource.REMOTE, (short,), PortfolioFilters())[0]
    assert short_result[2] is None

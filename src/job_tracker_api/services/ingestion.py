"""Ingestion service: run scrapers, upsert jobs, stamp filter results."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from job_tracker_api.domain.ingestion import (
    IngestedJob,
    IngestionRun,
    IngestionRunDraft,
    IngestionRunNotFoundError,
    IngestionRunRepository,
    IngestionRunStatus,
    IngestionUnsupportedError,
    JobFetcher,
)
from job_tracker_api.domain.job_documents import JobPatch
from job_tracker_api.domain.job_filters import FilterSubject, evaluate_filter_result
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.domain.jobs import Job, JobFilter, JobRepository
from job_tracker_api.domain.portfolio import PortfolioFilters, PortfolioRepository
from job_tracker_api.domain.requirement_extract import RequirementExtractor
from job_tracker_api.domain.validation import IngestionRunId
from job_tracker_api.services.ingestion_upserts import JobUpserter
from job_tracker_api.services.requirement_extract_llm import enrich_requirements

# Reevaluation is an explicit admin operation; bound it like exports.
REEVALUATE_MAX_JOBS = 10_000
_PAGE = 500


def _failure_error(failed: int) -> str | None:
    return f"{failed} item(s) failed validation" if failed else None


@dataclass(frozen=True, slots=True)
class IngestionDeps:
    """Repositories, fetchers, and optional extractor wired into the service."""

    jobs: JobRepository
    runs: IngestionRunRepository
    portfolio: PortfolioRepository
    fetchers: Mapping[JobSource, JobFetcher]
    requirement_extractor: RequirementExtractor | None = None
    # Days without a successful re-ingest after which a source's jobs
    # expire; <= 0 disables staleness expiry (INGESTION_STALE_DAYS).
    stale_after_days: int = 30


@dataclass(frozen=True, slots=True)
class _RunOutcome:
    """Counters + status for one recorded ingestion run."""

    started: datetime
    fetched: int
    inserted: int
    updated: int
    failed: int
    status: IngestionRunStatus
    error: str | None


class IngestionService:
    """Orchestrates fetch -> validate -> filter-evaluate -> upsert -> audit."""

    def __init__(self, deps: IngestionDeps) -> None:
        self._jobs = deps.jobs
        self._runs = deps.runs
        self._portfolio = deps.portfolio
        self._fetchers = deps.fetchers
        self._requirement_extractor = deps.requirement_extractor
        self._stale_after_days = deps.stale_after_days
        self._upserter = JobUpserter(deps.jobs, deps.requirement_extractor)

    def run_source(self, source: JobSource) -> IngestionRun:
        """Run one source synchronously and record the outcome."""
        started = datetime.now(UTC)
        fetcher = self._fetchers.get(source)
        if fetcher is None:
            return self._record_failure(
                source, started, f"no fetcher registered for {source.value}"
            )
        try:
            items = fetcher.fetch()
        except IngestionUnsupportedError as exc:
            return self._record_failure(source, started, str(exc))
        except Exception as exc:
            return self._record_failure(source, started, str(exc)[:500])
        return self._ingest_items(source, items, started, complete=fetcher.full_enumeration)

    def run_all(
        self, *, on_run: Callable[[IngestionRun], None] | None = None
    ) -> list[IngestionRun]:
        """Run every ingestible source; used by the worker/cron path.

        ``manual`` and ``other`` are not feeds and are skipped, as are
        sources with no registered fetcher (opted out via
        ``INGESTION_SOURCES``) — disabled sources must not record failed
        runs every cycle. ``on_run``
        fires after each source so callers can end the DB transaction before
        the next (potentially slow) network fetch — a single transaction held
        across all fetches trips ``idle_in_transaction_session_timeout``.
        """
        skipped = {JobSource.MANUAL, JobSource.OTHER}
        runs: list[IngestionRun] = []
        for source in JobSource:
            if source in skipped or source not in self._fetchers:
                continue
            run = self.run_source(source)
            runs.append(run)
            if on_run is not None:
                on_run(run)
        return runs

    def list_runs(self, *, limit: int, offset: int) -> tuple[list[IngestionRun], int]:
        return self._runs.list_all(limit=limit, offset=offset)

    def get_run(self, run_id: IngestionRunId) -> IngestionRun:
        run = self._runs.get(run_id)
        if run is None:
            raise IngestionRunNotFoundError(f"ingestion run {run_id} not found")
        return run

    def reevaluate_filters(self, *, source: JobSource | None) -> tuple[int, bool]:
        """Recompute ``filter_result`` for stored jobs; returns (count, truncated)."""
        filters = self._portfolio_filters()
        evaluated = 0
        offset = 0
        total = 0
        while evaluated < REEVALUATE_MAX_JOBS:
            page_size = min(_PAGE, REEVALUATE_MAX_JOBS - evaluated)
            jobs, total = self._jobs.list_filtered(
                filters=JobFilter(source=source),
                limit=page_size,
                offset=offset,
            )
            if not jobs:
                break
            self._reevaluate_jobs(jobs, filters)
            evaluated += len(jobs)
            offset += len(jobs)
            if len(jobs) < page_size:
                break
        return evaluated, offset < total

    def _reevaluate_jobs(self, jobs: list[Job], filters: PortfolioFilters) -> None:
        for job in jobs:
            result = evaluate_filter_result(
                subject=FilterSubject(
                    level=job.level, area=job.area, location=job.location, remote=job.remote
                ),
                filters=filters,
            )
            if result is not job.filter_result:
                self._jobs.update(job.id, JobPatch(filter_result=result))

    def _ingest_items(
        self,
        source: JobSource,
        items: tuple[IngestedJob, ...],
        started: datetime,
        *,
        complete: bool,
    ) -> IngestionRun:
        filters = self._portfolio_filters()
        results, failed = self._upserter.upsert_all(source, items, filters)
        if complete:
            self._upserter.close_unseen(source, items, results)
        self._expire_stale(source)
        inserted = sum(1 for _id, created, _c in results if created)
        llm_candidates = [c for _id, _created, c in results if c is not None]
        enrich_requirements(self._requirement_extractor, self._jobs, llm_candidates)
        status = IngestionRunStatus.PARTIAL if failed else IngestionRunStatus.SUCCEEDED
        return self._record(
            source,
            _RunOutcome(
                status=status,
                fetched=len(items),
                inserted=inserted,
                updated=len(results) - inserted,
                failed=failed,
                error=_failure_error(failed),
                started=started,
            ),
        )

    def _expire_stale(self, source: JobSource) -> None:
        """Close the source's jobs not re-ingested within the stale window.

        Runs only after a successful fetch+upsert — a failed run must
        never expire postings it could not observe.
        """
        if self._stale_after_days <= 0:
            return
        now = datetime.now(UTC)
        self._jobs.close_stale(
            source=source,
            closed_at=now,
            seen_before=now - timedelta(days=self._stale_after_days),
        )

    def _record_failure(self, source: JobSource, started: datetime, error: str) -> IngestionRun:
        return self._record(
            source,
            _RunOutcome(
                status=IngestionRunStatus.FAILED,
                fetched=0,
                inserted=0,
                updated=0,
                failed=0,
                error=error,
                started=started,
            ),
        )

    def _record(self, source: JobSource, outcome: _RunOutcome) -> IngestionRun:
        return self._runs.add(
            IngestionRunDraft(
                source=source,
                status=outcome.status,
                fetched=outcome.fetched,
                inserted=outcome.inserted,
                updated=outcome.updated,
                failed=outcome.failed,
                error=outcome.error,
                started_at=outcome.started,
                finished_at=datetime.now(UTC),
            )
        )

    def _portfolio_filters(self) -> PortfolioFilters:
        portfolio = self._portfolio.get()
        return portfolio.filters if portfolio is not None else PortfolioFilters()

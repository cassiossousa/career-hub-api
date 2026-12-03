"""Ingestion service: run scrapers, upsert jobs, stamp filter results."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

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
from job_tracker_api.domain.job_documents import JobDraft, JobPatch
from job_tracker_api.domain.job_filters import FilterSubject, evaluate_filter_result
from job_tracker_api.domain.job_repository import SeenSnapshot
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.domain.jobs import Job, JobFilter, JobRepository
from job_tracker_api.domain.portfolio import PortfolioFilters, PortfolioRepository
from job_tracker_api.domain.requirement_extract import RequirementExtractor
from job_tracker_api.domain.validation import (
    DomainValidationError,
    IngestionRunId,
    JobId,
)
from job_tracker_api.services.ingestion_draft import to_job_draft
from job_tracker_api.services.requirement_extract_llm import (
    ENRICH_MIN_DESCRIPTION_CHARS,
    ENRICH_MIN_HEURISTIC,
    EnrichCandidate,
    enrich_requirements,
)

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


@dataclass(frozen=True, slots=True)
class _RunOutcome:
    """Counters + status for one recorded ingestion run."""

    status: IngestionRunStatus
    fetched: int
    inserted: int
    updated: int
    failed: int
    error: str | None
    started: datetime


class IngestionService:
    """Orchestrates fetch -> validate -> filter-evaluate -> upsert -> audit."""

    def __init__(self, deps: IngestionDeps) -> None:
        self._jobs = deps.jobs
        self._runs = deps.runs
        self._portfolio = deps.portfolio
        self._fetchers = deps.fetchers
        self._requirement_extractor = deps.requirement_extractor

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

        ``manual`` and ``other`` are not feeds and are skipped. ``on_run``
        fires after each source so callers can end the DB transaction before
        the next (potentially slow) network fetch — a single transaction held
        across all fetches trips ``idle_in_transaction_session_timeout``.
        """
        skipped = {JobSource.MANUAL, JobSource.OTHER}
        runs: list[IngestionRun] = []
        for source in JobSource:
            if source in skipped:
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
        results, failed = self._upsert_all(source, items, filters)
        if complete:
            self._close_unseen(source, items, results)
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

    def _upsert_all(
        self,
        source: JobSource,
        items: tuple[IngestedJob, ...],
        filters: PortfolioFilters,
    ) -> tuple[list[tuple[JobId, bool, EnrichCandidate | None]], int]:
        seen_at = datetime.now(UTC)
        results: list[tuple[JobId, bool, EnrichCandidate | None]] = []
        failed = 0
        for item in items:
            result = self._upsert_item(source, item, filters, seen_at)
            if result is None:
                failed += 1
            else:
                results.append(result)
        return results, failed

    def _close_unseen(
        self,
        source: JobSource,
        items: tuple[IngestedJob, ...],
        results: list[tuple[JobId, bool, EnrichCandidate | None]],
    ) -> None:
        self._jobs.close_unseen(
            source=source,
            closed_at=datetime.now(UTC),
            seen=SeenSnapshot(
                refreshed_ids=tuple(job_id for job_id, _created, _c in results),
                seen_urls=tuple(item.url for item in items),
                seen_external_ids=tuple(
                    item.external_id for item in items if item.external_id is not None
                ),
            ),
        )

    def _upsert_item(
        self,
        source: JobSource,
        item: IngestedJob,
        filters: PortfolioFilters,
        seen_at: datetime,
    ) -> tuple[JobId, bool, EnrichCandidate | None] | None:
        """Validate + upsert one item; ``None`` when it fails validation."""
        try:
            draft = to_job_draft(source, item, filters)
        except DomainValidationError:
            return None
        job, created = self._jobs.upsert_seen(draft, seen_at=seen_at)
        candidate = self._enrich_candidate(draft, item, job.id)
        return job.id, created, candidate

    def _enrich_candidate(
        self, draft: JobDraft, item: IngestedJob, job_id: JobId
    ) -> EnrichCandidate | None:
        if self._requirement_extractor is None:
            return None
        if len(draft.requirements) >= ENRICH_MIN_HEURISTIC:
            return None
        if len(item.description) < ENRICH_MIN_DESCRIPTION_CHARS:
            return None
        return (job_id, item.title, item.description, item.source_score)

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

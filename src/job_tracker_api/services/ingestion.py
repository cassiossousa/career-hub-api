"""Ingestion service: run scrapers, upsert jobs, stamp filter results."""

from __future__ import annotations

from collections.abc import Mapping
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
from job_tracker_api.domain.job_filters import evaluate_filter_result
from job_tracker_api.domain.job_types import JobArea, JobLevel, JobSource
from job_tracker_api.domain.jobs import JobFilter, JobRepository
from job_tracker_api.domain.portfolio import PortfolioFilters, PortfolioRepository
from job_tracker_api.domain.validation import (
    DomainValidationError,
    IngestionRunId,
)

# Reevaluation is an explicit admin operation; bound it like exports.
REEVALUATE_MAX_JOBS = 10_000
_PAGE = 500


class IngestionService:
    """Orchestrates fetch -> validate -> filter-evaluate -> upsert -> audit."""

    def __init__(
        self,
        jobs: JobRepository,
        runs: IngestionRunRepository,
        portfolio: PortfolioRepository,
        fetchers: Mapping[JobSource, JobFetcher],
    ) -> None:
        self._jobs = jobs
        self._runs = runs
        self._portfolio = portfolio
        self._fetchers = fetchers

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
        return self._ingest_items(source, items, started)

    def run_all(self) -> list[IngestionRun]:
        """Run every ingestible source; used by the worker/cron path.

        ``manual`` and ``other`` are not feeds and are skipped.
        """
        skipped = {JobSource.MANUAL, JobSource.OTHER}
        return [self.run_source(source) for source in JobSource if source not in skipped]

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
            for job in jobs:
                result = evaluate_filter_result(
                    level=job.level,
                    area=job.area,
                    location=job.location,
                    remote=job.remote,
                    filters=filters,
                )
                if result is not job.filter_result:
                    self._jobs.update(job.id, JobPatch(filter_result=result))
            evaluated += len(jobs)
            offset += len(jobs)
            if len(jobs) < page_size:
                break
        return evaluated, offset < total

    def _ingest_items(
        self,
        source: JobSource,
        items: tuple[IngestedJob, ...],
        started: datetime,
    ) -> IngestionRun:
        filters = self._portfolio_filters()
        seen_at = datetime.now(UTC)
        inserted = updated = failed = 0
        for item in items:
            try:
                draft = self._to_draft(source, item, filters)
            except DomainValidationError:
                failed += 1
                continue
            _, created = self._jobs.upsert_seen(draft, seen_at=seen_at)
            if created:
                inserted += 1
            else:
                updated += 1
        status = IngestionRunStatus.PARTIAL if failed else IngestionRunStatus.SUCCEEDED
        return self._record(
            source,
            status,
            fetched=len(items),
            inserted=inserted,
            updated=updated,
            failed=failed,
            error=None if not failed else f"{failed} item(s) failed validation",
            started=started,
        )

    def _record_failure(self, source: JobSource, started: datetime, error: str) -> IngestionRun:
        return self._record(
            source,
            IngestionRunStatus.FAILED,
            fetched=0,
            inserted=0,
            updated=0,
            failed=0,
            error=error,
            started=started,
        )

    def _record(
        self,
        source: JobSource,
        status: IngestionRunStatus,
        *,
        fetched: int,
        inserted: int,
        updated: int,
        failed: int,
        error: str | None,
        started: datetime,
    ) -> IngestionRun:
        return self._runs.add(
            IngestionRunDraft(
                source=source,
                status=status,
                fetched=fetched,
                inserted=inserted,
                updated=updated,
                failed=failed,
                error=error,
                started_at=started,
                finished_at=datetime.now(UTC),
            )
        )

    def _portfolio_filters(self) -> PortfolioFilters:
        portfolio = self._portfolio.get()
        return portfolio.filters if portfolio is not None else PortfolioFilters()

    @staticmethod
    def _to_draft(source: JobSource, item: IngestedJob, filters: PortfolioFilters) -> JobDraft:
        level = item.level or JobLevel.UNKNOWN
        area = item.area or JobArea.OTHER
        result = evaluate_filter_result(
            level=level,
            area=area,
            location=item.location,
            remote=item.remote,
            filters=filters,
        )
        return JobDraft(
            source=source,
            url=item.url,
            title=item.title,
            company=item.company,
            location=item.location,
            external_id=item.external_id,
            description=item.description,
            remote=item.remote,
            posted_at=item.posted_at,
            area=area,
            level=level,
            salary_min=item.salary_min,
            salary_max=item.salary_max,
            filter_result=result,
        )

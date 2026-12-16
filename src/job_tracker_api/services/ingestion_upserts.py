"""Job upsert pipeline for ``IngestionService``.

Split from ``ingestion.py`` to keep the service under the module-length
cap: validates each fetched item, upserts with seen-stamps, closes
unseen postings after a complete enumeration, and collects LLM
requirement-enrichment candidates.
"""

from __future__ import annotations

from datetime import UTC, datetime

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_documents import JobDraft
from job_tracker_api.domain.job_repository import SeenSnapshot
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.domain.jobs import JobRepository
from job_tracker_api.domain.portfolio import PortfolioFilters
from job_tracker_api.domain.requirement_extract import RequirementExtractor
from job_tracker_api.domain.validation import DomainValidationError, JobId
from job_tracker_api.services.ingestion_draft import to_job_draft
from job_tracker_api.services.requirement_extract_llm import (
    ENRICH_MIN_DESCRIPTION_CHARS,
    ENRICH_MIN_HEURISTIC,
    EnrichCandidate,
)

UpsertResult = tuple[JobId, bool, EnrichCandidate | None]


class JobUpserter:
    """Upserts fetched items and closes unseen postings for one source."""

    def __init__(
        self, jobs: JobRepository, requirement_extractor: RequirementExtractor | None
    ) -> None:
        self._jobs = jobs
        self._requirement_extractor = requirement_extractor

    def upsert_all(
        self,
        source: JobSource,
        items: tuple[IngestedJob, ...],
        filters: PortfolioFilters,
    ) -> tuple[list[UpsertResult], int]:
        seen_at = datetime.now(UTC)
        results: list[UpsertResult] = []
        failed = 0
        for item in items:
            result = self._upsert_item(source, item, filters, seen_at)
            if result is None:
                failed += 1
            else:
                results.append(result)
        return results, failed

    def close_unseen(
        self,
        source: JobSource,
        items: tuple[IngestedJob, ...],
        results: list[UpsertResult],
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
    ) -> UpsertResult | None:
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

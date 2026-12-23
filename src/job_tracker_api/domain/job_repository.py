"""Job repository protocol: persistence contract for the job service.

Split from ``jobs.py`` to keep the entity/filter module under the length
cap; re-exported there so ``domain.jobs`` import paths stay stable.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Protocol

from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.domain.validation import JobId

if TYPE_CHECKING:
    from job_tracker_api.domain.job_documents import JobDraft, JobPatch
    from job_tracker_api.domain.jobs import Job, JobFilter, JobStats


@dataclass(frozen=True, slots=True)
class SeenSnapshot:
    """What one complete source enumeration observed, for close detection."""

    refreshed_ids: tuple[JobId, ...]
    seen_urls: tuple[str, ...]
    seen_external_ids: tuple[str, ...]


class JobRepository(Protocol):
    """Persistence contract used by the job service."""

    def list_filtered(
        self, *, filters: JobFilter, limit: int, offset: int
    ) -> tuple[list[Job], int]:
        """Return jobs matching filters, newest first by posted_at."""

    def get(self, job_id: JobId) -> Job | None:
        """Return a single job by id, or None."""

    def get_many(self, job_ids: tuple[JobId, ...]) -> dict[JobId, Job]:
        """Return jobs keyed by id for the given ids (batch lookup)."""

    def add(self, draft: JobDraft) -> Job:
        """Persist a validated draft and return the stored job."""

    def update(self, job_id: JobId, patch: JobPatch) -> Job | None:
        """Apply a partial update and return the updated job, or None."""

    def set_favorite(self, job_id: JobId, favorite: bool) -> Job | None:
        """Set the favorite flag and return the job, or None when missing."""

    def set_discarded(self, job_id: JobId, discarded_at: datetime | None) -> Job | None:
        """Set or clear the discard timestamp and return the job, or None."""

    def find_by_dedup(self, *, source: JobSource, external_id: str | None, url: str) -> Job | None:
        """Return an existing job conflicting on url or (source, external_id)."""

    def upsert_seen(self, draft: JobDraft, *, seen_at: datetime) -> tuple[Job, bool]:
        """Insert or refresh an ingested job; returns ``(job, created)``.

        On dedup hit the mutable fields are overwritten from ``draft``,
        ``last_seen_at`` is stamped with ``seen_at``, and ``closed_at``
        is cleared — a reappearing posting reopens.
        """

    def close_unseen(
        self,
        *,
        source: JobSource,
        closed_at: datetime,
        seen: SeenSnapshot,
    ) -> int:
        """Mark jobs absent from a complete source enumeration as closed.

        Only call after a fetcher that declares ``full_enumeration``
        returned successfully. A job is closed when it was previously
        seen by ingestion (``last_seen_at`` set — manual jobs are never
        closed), is not already closed, was not refreshed in this run
        (``seen.refreshed_ids``), and matches no fetched item's ``url``
        or ``(source, external_id)`` — the last clause keeps postings
        that failed draft validation from being wrongly closed. Returns
        the number of jobs marked.
        """

    def close_stale(
        self,
        *,
        source: JobSource,
        closed_at: datetime,
        seen_before: datetime,
    ) -> int:
        """Mark a source's jobs unseen since ``seen_before`` as closed.

        Staleness expiry complements ``close_unseen`` for partial feeds:
        absence from a page window proves nothing, but a posting that has
        not been successfully re-ingested within the window is treated
        as expired. A job qualifies when it belongs to ``source``, was
        previously seen by ingestion (``last_seen_at`` set — manual jobs
        are never closed), is not already closed, and has
        ``last_seen_at < seen_before``. Returns the number marked.
        """

    def stats(self) -> JobStats:
        """Return aggregated statistics for the dashboard."""

    def list_salary_candidates(self, *, max_age_days: int, limit: int) -> list[Job]:
        """Return salary-disclosed jobs within the age window, newest first.

        Only rows with both ``salary_min`` and ``salary_max`` set and a
        non-null ``posted_at`` within ``max_age_days`` of now qualify.
        Currency/period normalization is the benchmark service's job.
        """

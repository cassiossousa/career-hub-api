"""Job lifecycle writes: closing postings absent from a full enumeration.

Split from ``jobs.py`` to keep the repository under the module length
cap. Only call after a fetcher that declares ``full_enumeration``
returned successfully — a partial page window proves nothing.
"""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import or_
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.domain.validation import JobId
from job_tracker_api.infrastructure.models import JobModel


def close_unseen_jobs(
    session: Session,
    *,
    source: JobSource,
    closed_at: datetime,
    refreshed_ids: tuple[JobId, ...],
    seen_urls: tuple[str, ...],
    seen_external_ids: tuple[str, ...],
) -> int:
    """Mark jobs absent from a complete source enumeration as closed.

    A job is closed when it was previously seen by ingestion
    (``last_seen_at`` set — manual jobs are never closed), is not
    already closed, was not refreshed in this run (``refreshed_ids``),
    and matches no fetched item's ``url`` or ``(source, external_id)`` —
    the last clause keeps postings that failed draft validation from
    being wrongly closed. Returns the number of jobs marked.
    """
    still_listed: list[sa.ColumnElement[bool]] = []
    if seen_urls:
        still_listed.append(JobModel.url.in_(seen_urls))
    if seen_external_ids:
        # ``external_id IN (...)`` is NULL — not false — for NULL
        # external_ids, which would wrongly shield them from closing.
        still_listed.append(
            sa.and_(
                JobModel.external_id.is_not(None),
                JobModel.external_id.in_(seen_external_ids),
            )
        )
    clauses: list[sa.ColumnElement[bool]] = [
        JobModel.source == source.value,
        JobModel.last_seen_at.is_not(None),
        JobModel.closed_at.is_(None),
    ]
    if refreshed_ids:
        clauses.append(JobModel.id.not_in([int(i) for i in refreshed_ids]))
    if still_listed:
        clauses.append(~or_(*still_listed))
    result = session.execute(sa.update(JobModel).where(*clauses).values(closed_at=closed_at))
    if not isinstance(result, CursorResult):
        return 0
    return int(result.rowcount)

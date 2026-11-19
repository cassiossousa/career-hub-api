"""Job stats aggregation queries, split from the repository for size."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy import func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from job_tracker_api.domain.applications import ApplicationStatus
from job_tracker_api.domain.jobs import JobStats
from job_tracker_api.infrastructure.models import ApplicationModel, JobModel


def job_stats(session: Session) -> JobStats:
    """Aggregate totals, groupings, filter/app status counts, age buckets."""
    total = int(session.scalar(select(func.count()).select_from(JobModel)) or 0)
    filtered_rows = session.execute(
        select(JobModel.filter_result, func.count()).group_by(JobModel.filter_result)
    ).all()
    filtered = {str(result): int(count) for result, count in filtered_rows}
    status_rows = session.execute(
        select(ApplicationModel.status, func.count()).group_by(ApplicationModel.status)
    ).all()
    apps_by_status = {
        ApplicationStatus(str(status)).value: int(count) for status, count in status_rows
    }
    avg_score = session.scalar(select(func.avg(JobModel.match_score)))
    return JobStats(
        total=total,
        by_source=_grouped(session, JobModel.source),
        by_level=_grouped(session, JobModel.level),
        by_area=_grouped(session, JobModel.area),
        filtered=filtered,
        applications_by_status=apps_by_status,
        avg_match_score=float(avg_score) if avg_score is not None else None,
        jobs_by_age=_age_buckets(session),
    )


def _grouped(
    session: Session, column: sa.ColumnElement[str] | InstrumentedAttribute[str]
) -> dict[str, int]:
    rows = session.execute(select(column, func.count()).group_by(column)).all()
    return {str(key): int(count) for key, count in rows}


def _age_buckets(session: Session) -> dict[str, int]:
    now = datetime.now(UTC)
    bucket: sa.ColumnElement[str] = sa.case(
        (JobModel.posted_at.is_(None), "unknown"),
        (JobModel.posted_at >= now - timedelta(days=1), "<1d"),
        (JobModel.posted_at >= now - timedelta(days=7), "1-7d"),
        (JobModel.posted_at >= now - timedelta(days=30), "7-30d"),
        else_=">30d",
    )
    rows = session.execute(select(bucket, func.count()).group_by(bucket)).all()
    return {str(key): int(count) for key, count in rows}

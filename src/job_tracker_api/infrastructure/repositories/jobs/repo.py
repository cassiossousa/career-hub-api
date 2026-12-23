"""Job persistence: filtered listing, dedup, stats. Reads retry on transient errors."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.job_repository import SeenSnapshot
from job_tracker_api.domain.jobs import (
    Job,
    JobArea,
    JobDiscardedFilter,
    JobDraft,
    JobFilter,
    JobFilterResult,
    JobLevel,
    JobPatch,
    JobSortOrder,
    JobSource,
    JobStats,
    SalaryPeriod,
)
from job_tracker_api.domain.validation import JobId
from job_tracker_api.infrastructure.models import JobModel
from job_tracker_api.infrastructure.repositories._common import flush_translating_errors
from job_tracker_api.infrastructure.repositories._job_rows import (
    apply_ingested_fields,
    apply_job_patch,
    categorical_clauses,
    requirements_from_json,
    requirements_to_json,
)
from job_tracker_api.infrastructure.repositories.jobs_close import (
    close_stale_jobs,
    close_unseen_jobs,
)
from job_tracker_api.infrastructure.repositories.jobs_stats import job_stats
from job_tracker_api.infrastructure.resilience import retry_read

# Dedup/uniqueness rationale: .agents/context/0010-job-tracker-domain.md


def _new_model(draft: JobDraft) -> JobModel:
    return JobModel(
        source=draft.source.value,
        external_id=draft.external_id,
        url=draft.url,
        title=draft.title,
        company=draft.company,
        location=draft.location,
        area=draft.area.value,
        level=draft.level.value,
        contract_type=draft.contract_type,
        description=draft.description,
        remote=draft.remote,
        salary_min=draft.salary_min,
        salary_max=draft.salary_max,
        currency=draft.currency,
        salary_period=draft.salary_period.value,
        posted_at=draft.posted_at,
        requirements=requirements_to_json(draft.requirements),
        filter_result=draft.filter_result.value,
        tags=list(draft.tags),
    )


def _where_clauses(filters: JobFilter) -> list[sa.ColumnElement[bool]]:
    clauses: list[sa.ColumnElement[bool]] = []
    if filters.source is not None:
        clauses.append(JobModel.source == filters.source.value)
    clauses.extend(categorical_clauses(filters))
    if filters.remote_only is True:
        clauses.append(JobModel.remote.is_(True))
    if filters.max_age_days is not None:
        cutoff = datetime.now(UTC) - timedelta(days=filters.max_age_days)
        clauses.append(JobModel.posted_at >= cutoff)
    if filters.tag is not None:
        clauses.append(JobModel.tags.contains([filters.tag]))
    clauses.extend(_annotation_clauses(filters))
    return clauses


def _annotation_clauses(filters: JobFilter) -> list[sa.ColumnElement[bool]]:
    clauses: list[sa.ColumnElement[bool]] = []
    if filters.favorite_only:
        clauses.append(JobModel.is_favorite.is_(True))
    if filters.discarded is JobDiscardedFilter.EXCLUDE:
        clauses.append(JobModel.discarded_at.is_(None))
    elif filters.discarded is JobDiscardedFilter.ONLY:
        clauses.append(JobModel.discarded_at.is_not(None))
    return clauses


def _order_by(sort: JobSortOrder) -> list[sa.sql.ColumnExpressionArgument[object]]:
    posted = JobModel.posted_at.desc().nullslast()
    return [posted, JobModel.id.desc()]


def _to_domain(model: JobModel) -> Job:
    return Job(
        id=JobId(model.id),
        source=JobSource(model.source),
        url=model.url,
        title=model.title,
        company=model.company,
        location=model.location,
        area=JobArea(model.area),
        level=JobLevel(model.level),
        external_id=model.external_id,
        contract_type=model.contract_type,
        description=model.description,
        remote=model.remote,
        salary_min=model.salary_min,
        salary_max=model.salary_max,
        currency=model.currency,
        salary_period=SalaryPeriod(model.salary_period),
        posted_at=model.posted_at,
        last_seen_at=model.last_seen_at,
        closed_at=model.closed_at,
        requirements=requirements_from_json(model.requirements),
        filter_result=JobFilterResult(model.filter_result),
        tags=tuple(model.tags or ()),
        created_at=model.created_at,
        is_favorite=model.is_favorite,
        discarded_at=model.discarded_at,
    )


class SqlAlchemyJobRepository:
    """Job persistence. Reads retry on transient OperationalError."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def list_filtered(
        self, *, filters: JobFilter, limit: int, offset: int
    ) -> tuple[list[Job], int]:
        clauses = _where_clauses(filters)
        total = self._session.scalar(select(func.count()).select_from(JobModel).where(*clauses))
        stmt = (
            select(JobModel)
            .where(*clauses)
            .order_by(*_order_by(filters.sort))
            .limit(limit)
            .offset(offset)
        )
        rows = self._session.scalars(stmt).all()
        return [_to_domain(row) for row in rows], int(total or 0)

    @retry_read
    def get(self, job_id: JobId) -> Job | None:
        row = self._session.get(JobModel, int(job_id))
        return _to_domain(row) if row is not None else None

    @retry_read
    def get_many(self, job_ids: tuple[JobId, ...]) -> dict[JobId, Job]:
        if not job_ids:
            return {}
        stmt = select(JobModel).where(JobModel.id.in_([int(i) for i in job_ids]))
        rows = self._session.scalars(stmt).all()
        return {JobId(row.id): _to_domain(row) for row in rows}

    @retry_read
    def find_by_dedup(self, *, source: JobSource, external_id: str | None, url: str) -> Job | None:
        clauses: list[sa.ColumnElement[bool]] = [JobModel.url == url]
        if external_id is not None:
            clauses.append(
                sa.and_(
                    JobModel.source == source.value,
                    JobModel.external_id == external_id,
                )
            )
        row = self._session.scalars(select(JobModel).where(or_(*clauses)).limit(1)).first()
        return _to_domain(row) if row is not None else None

    def add(self, draft: JobDraft) -> Job:
        model = _new_model(draft)
        self._session.add(model)
        flush_translating_errors(
            self._session,
            duplicate_message="job already exists",
            constraint_message="job violates a data constraint",
        )
        return _to_domain(model)

    def upsert_seen(self, draft: JobDraft, *, seen_at: datetime) -> tuple[Job, bool]:
        existing = self.find_by_dedup(
            source=draft.source, external_id=draft.external_id, url=draft.url
        )
        if existing is None:
            model = _new_model(draft)
            model.last_seen_at = seen_at
            self._session.add(model)
            flush_translating_errors(
                self._session,
                duplicate_message="job already exists",
                constraint_message="job violates a data constraint",
            )
            return _to_domain(model), True
        existing_model = self._session.get(JobModel, int(existing.id))
        if existing_model is None:
            # Row vanished between dedup check and fetch — treat as insert.
            return self.upsert_seen(draft, seen_at=seen_at)
        apply_ingested_fields(existing_model, draft)
        existing_model.last_seen_at = seen_at
        existing_model.closed_at = None
        flush_translating_errors(
            self._session, constraint_message="job update violates a data constraint"
        )
        return _to_domain(existing_model), False

    def close_unseen(
        self,
        *,
        source: JobSource,
        closed_at: datetime,
        seen: SeenSnapshot,
    ) -> int:
        return close_unseen_jobs(
            self._session,
            source=source,
            closed_at=closed_at,
            seen=seen,
        )

    def close_stale(
        self,
        *,
        source: JobSource,
        closed_at: datetime,
        seen_before: datetime,
    ) -> int:
        return close_stale_jobs(
            self._session,
            source=source,
            closed_at=closed_at,
            seen_before=seen_before,
        )

    def update(self, job_id: JobId, patch: JobPatch) -> Job | None:
        model = self._session.get(JobModel, int(job_id))
        if model is None:
            return None
        apply_job_patch(model, patch)
        flush_translating_errors(
            self._session, constraint_message="job update violates a data constraint"
        )
        return _to_domain(model)

    def set_favorite(self, job_id: JobId, favorite: bool) -> Job | None:
        model = self._session.get(JobModel, int(job_id))
        if model is None:
            return None
        model.is_favorite = favorite
        flush_translating_errors(
            self._session, constraint_message="job update violates a data constraint"
        )
        return _to_domain(model)

    def set_discarded(self, job_id: JobId, discarded_at: datetime | None) -> Job | None:
        model = self._session.get(JobModel, int(job_id))
        if model is None:
            return None
        model.discarded_at = discarded_at
        flush_translating_errors(
            self._session, constraint_message="job update violates a data constraint"
        )
        return _to_domain(model)

    @retry_read
    def stats(self) -> JobStats:
        return job_stats(self._session)

    @retry_read
    def list_salary_candidates(self, *, max_age_days: int, limit: int) -> list[Job]:
        cutoff = datetime.now(UTC) - timedelta(days=max_age_days)
        stmt = (
            select(JobModel)
            .where(
                JobModel.salary_min.is_not(None),
                JobModel.salary_max.is_not(None),
                JobModel.posted_at.is_not(None),
                JobModel.posted_at >= cutoff,
            )
            .order_by(JobModel.posted_at.desc(), JobModel.id.desc())
            .limit(limit)
        )
        rows = self._session.scalars(stmt).all()
        return [_to_domain(row) for row in rows]

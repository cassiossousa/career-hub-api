"""Job persistence: filtered listing, dedup, stats. Reads retry on transient errors."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy import func, or_, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from job_tracker_api.domain.jobs import (
    Job,
    JobArea,
    JobDraft,
    JobFilter,
    JobFilterResult,
    JobLevel,
    JobPatch,
    JobSortOrder,
    JobSource,
    JobStats,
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
from job_tracker_api.infrastructure.repositories.jobs_stats import job_stats
from job_tracker_api.infrastructure.resilience import retry_read

# Dedup/uniqueness rationale: .agents/context/0010-job-tracker-domain.md


class SqlAlchemyJobRepository:
    """Job persistence. Reads retry on transient OperationalError."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def list_filtered(
        self, *, filters: JobFilter, limit: int, offset: int
    ) -> tuple[list[Job], int]:
        clauses = self._where_clauses(filters)
        total = self._session.scalar(select(func.count()).select_from(JobModel).where(*clauses))
        stmt = (
            select(JobModel)
            .where(*clauses)
            .order_by(*self._order_by(filters.sort))
            .limit(limit)
            .offset(offset)
        )
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    @retry_read
    def get(self, job_id: JobId) -> Job | None:
        row = self._session.get(JobModel, int(job_id))
        return self._to_domain(row) if row is not None else None

    @retry_read
    def get_many(self, job_ids: tuple[JobId, ...]) -> dict[JobId, Job]:
        if not job_ids:
            return {}
        stmt = select(JobModel).where(JobModel.id.in_([int(i) for i in job_ids]))
        rows = self._session.scalars(stmt).all()
        return {JobId(row.id): self._to_domain(row) for row in rows}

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
        return self._to_domain(row) if row is not None else None

    def add(self, draft: JobDraft) -> Job:
        model = self._new_model(draft)
        self._session.add(model)
        flush_translating_errors(
            self._session,
            duplicate_message="job already exists",
            constraint_message="job violates a data constraint",
        )
        return self._to_domain(model)

    def upsert_seen(self, draft: JobDraft, *, seen_at: datetime) -> tuple[Job, bool]:
        existing = self.find_by_dedup(
            source=draft.source, external_id=draft.external_id, url=draft.url
        )
        if existing is None:
            model = self._new_model(draft)
            model.last_seen_at = seen_at
            self._session.add(model)
            flush_translating_errors(
                self._session,
                duplicate_message="job already exists",
                constraint_message="job violates a data constraint",
            )
            return self._to_domain(model), True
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
        return self._to_domain(existing_model), False

    def close_unseen(
        self,
        *,
        source: JobSource,
        closed_at: datetime,
        refreshed_ids: tuple[JobId, ...],
        seen_urls: tuple[str, ...],
        seen_external_ids: tuple[str, ...],
    ) -> int:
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
        result = self._session.execute(
            sa.update(JobModel).where(*clauses).values(closed_at=closed_at)
        )
        if not isinstance(result, CursorResult):
            return 0
        return int(result.rowcount)

    @staticmethod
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
            posted_at=draft.posted_at,
            requirements=requirements_to_json(draft.requirements),
            filter_result=draft.filter_result.value,
            tags=list(draft.tags),
        )

    def update(self, job_id: JobId, patch: JobPatch) -> Job | None:
        model = self._session.get(JobModel, int(job_id))
        if model is None:
            return None
        apply_job_patch(model, patch)
        flush_translating_errors(
            self._session, constraint_message="job update violates a data constraint"
        )
        return self._to_domain(model)

    @retry_read
    def stats(self) -> JobStats:
        return job_stats(self._session)

    def _where_clauses(self, filters: JobFilter) -> list[sa.ColumnElement[bool]]:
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
        return clauses

    def _order_by(self, sort: JobSortOrder) -> list[sa.sql.ColumnExpressionArgument[object]]:
        posted = JobModel.posted_at.desc().nullslast()
        return [posted, JobModel.id.desc()]

    @staticmethod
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
            posted_at=model.posted_at,
            last_seen_at=model.last_seen_at,
            closed_at=model.closed_at,
            requirements=requirements_from_json(model.requirements),
            filter_result=JobFilterResult(model.filter_result),
            tags=tuple(model.tags or ()),
            created_at=model.created_at,
        )

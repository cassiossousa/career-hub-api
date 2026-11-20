"""Job persistence: filtered listing, dedup, stats. Reads retry on transient errors."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy import func, or_, select
from sqlalchemy.orm import InstrumentedAttribute, Session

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
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.validation import JobId
from job_tracker_api.infrastructure.models import JobModel
from job_tracker_api.infrastructure.repositories._common import flush_translating_errors
from job_tracker_api.infrastructure.repositories.jobs_stats import job_stats
from job_tracker_api.infrastructure.resilience import retry_read

# Dedup/uniqueness rationale: docs/adr/0010-job-tracker-domain.md


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _like_clause(
    column: sa.ColumnElement[str] | InstrumentedAttribute[str], needle: str
) -> sa.ColumnElement[bool]:
    return column.ilike(f"%{_escape_like(needle)}%", escape="\\")


def _requirements_to_json(requirements: tuple[Requirement, ...]) -> list[dict[str, object]]:
    return [
        {
            "text": req.text,
            "classification": req.classification.value,
            "weight": req.weight,
        }
        for req in requirements
    ]


def _requirements_from_json(raw: list[dict[str, object]]) -> tuple[Requirement, ...]:
    result: list[Requirement] = []
    for item in raw:
        result.append(
            Requirement(
                text=str(item["text"]),
                classification=RequirementClassification(str(item["classification"])),
                weight=_as_int(item.get("weight", 5)),
            )
        )
    return tuple(result)


def _as_int(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("weight must be an integer")
    if isinstance(value, int):
        return value
    return int(str(value))


def _apply_job_patch_scalars(model: JobModel, patch: JobPatch) -> None:
    if patch.title is not None:
        model.title = patch.title
    if patch.company is not None:
        model.company = patch.company
    if patch.location is not None:
        model.location = patch.location
    if patch.contract_type is not None:
        model.contract_type = patch.contract_type
    if patch.description is not None:
        model.description = patch.description
    if patch.currency is not None:
        model.currency = patch.currency


def _apply_job_patch_values(model: JobModel, patch: JobPatch) -> None:
    if patch.remote is not None:
        model.remote = patch.remote
    if patch.salary_min is not None:
        model.salary_min = patch.salary_min
    if patch.salary_max is not None:
        model.salary_max = patch.salary_max
    if patch.posted_at is not None:
        model.posted_at = patch.posted_at


def _apply_job_patch_relations(model: JobModel, patch: JobPatch) -> None:
    if patch.area is not None:
        model.area = patch.area.value
    if patch.level is not None:
        model.level = patch.level.value
    if patch.requirements is not None:
        model.requirements = _requirements_to_json(patch.requirements)
    if patch.filter_result is not None:
        model.filter_result = patch.filter_result.value
    if patch.tags is not None:
        model.tags = list(patch.tags)


def _apply_job_patch(model: JobModel, patch: JobPatch) -> None:
    _apply_job_patch_scalars(model, patch)
    _apply_job_patch_values(model, patch)
    _apply_job_patch_relations(model, patch)


def _categorical_clauses(filters: JobFilter) -> list[sa.ColumnElement[bool]]:
    """Level/area/location constraints: singular params override whitelists."""
    clauses: list[sa.ColumnElement[bool]] = []
    level_values = [level.value for level in filters.levels]
    if filters.level is not None:
        level_values = [filters.level.value]
    if level_values:
        clauses.append(JobModel.level.in_(level_values))
    area_values = [area.value for area in filters.areas]
    if filters.area is not None:
        area_values = [filters.area.value]
    if area_values:
        clauses.append(JobModel.area.in_(area_values))
    if filters.location is not None:
        clauses.append(_like_clause(JobModel.location, filters.location))
    for loc in filters.locations:
        clauses.append(_like_clause(JobModel.location, loc))
    return clauses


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
        model = JobModel(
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
            requirements=_requirements_to_json(draft.requirements),
            filter_result=draft.filter_result.value,
            tags=list(draft.tags),
        )
        self._session.add(model)
        flush_translating_errors(
            self._session,
            duplicate_message="job already exists",
            constraint_message="job violates a data constraint",
        )
        return self._to_domain(model)

    def update(self, job_id: JobId, patch: JobPatch) -> Job | None:
        model = self._session.get(JobModel, int(job_id))
        if model is None:
            return None
        _apply_job_patch(model, patch)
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
        clauses.extend(_categorical_clauses(filters))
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
            requirements=_requirements_from_json(model.requirements),
            filter_result=JobFilterResult(model.filter_result),
            tags=tuple(model.tags or ()),
            created_at=model.created_at,
        )

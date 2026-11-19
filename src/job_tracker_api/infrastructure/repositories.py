"""SQLAlchemy persistence implementations for jobs, applications, portfolio."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from psycopg.errors import UniqueViolation
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import InstrumentedAttribute, Session

from job_tracker_api.domain.applications import (
    Application,
    ApplicationDraft,
    ApplicationPatch,
    ApplicationStatus,
)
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
from job_tracker_api.domain.portfolio import Portfolio, PortfolioContent
from job_tracker_api.domain.validation import (
    ApplicationId,
    DuplicateJobError,
    JobId,
    PortfolioId,
)
from job_tracker_api.infrastructure.models import (
    ApplicationModel,
    JobModel,
    PortfolioModel,
)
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
    if patch.match_score is not None:
        model.match_score = patch.match_score


def _apply_job_patch_relations(model: JobModel, patch: JobPatch) -> None:
    if patch.area is not None:
        model.area = patch.area.value
    if patch.level is not None:
        model.level = patch.level.value
    if patch.requirements is not None:
        model.requirements = _requirements_to_json(patch.requirements)
    if patch.filter_result is not None:
        model.filter_result = patch.filter_result.value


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
            match_score=draft.match_score,
            requirements=_requirements_to_json(draft.requirements),
            filter_result=draft.filter_result.value,
        )
        self._session.add(model)
        try:
            with self._session.begin_nested():
                self._session.flush()
        except IntegrityError as exc:
            if isinstance(exc.orig, UniqueViolation):
                raise DuplicateJobError("job already exists") from exc
            raise
        return self._to_domain(model)

    def update(self, job_id: JobId, patch: JobPatch) -> Job | None:
        model = self._session.get(JobModel, int(job_id))
        if model is None:
            return None
        _apply_job_patch(model, patch)
        self._session.flush()
        return self._to_domain(model)

    @retry_read
    def stats(self) -> JobStats:
        total = int(self._session.scalar(select(func.count()).select_from(JobModel)) or 0)
        filtered_rows = self._session.execute(
            select(JobModel.filter_result, func.count()).group_by(JobModel.filter_result)
        ).all()
        filtered = {str(result): int(count) for result, count in filtered_rows}
        status_rows = self._session.execute(
            select(ApplicationModel.status, func.count()).group_by(ApplicationModel.status)
        ).all()
        apps_by_status = {
            ApplicationStatus(str(status)).value: int(count) for status, count in status_rows
        }
        avg_score = self._session.scalar(select(func.avg(JobModel.match_score)))
        return JobStats(
            total=total,
            by_source=self._grouped(JobModel.source),
            by_level=self._grouped(JobModel.level),
            by_area=self._grouped(JobModel.area),
            filtered=filtered,
            applications_by_status=apps_by_status,
            avg_match_score=float(avg_score) if avg_score is not None else None,
            jobs_by_age=self._age_buckets(),
        )

    def _grouped(
        self, column: sa.ColumnElement[str] | InstrumentedAttribute[str]
    ) -> dict[str, int]:
        rows = self._session.execute(select(column, func.count()).group_by(column)).all()
        return {str(key): int(count) for key, count in rows}

    def _age_buckets(self) -> dict[str, int]:
        now = datetime.now(UTC)
        bucket: sa.ColumnElement[str] = sa.case(
            (JobModel.posted_at.is_(None), "unknown"),
            (JobModel.posted_at >= now - timedelta(days=1), "<1d"),
            (JobModel.posted_at >= now - timedelta(days=7), "1-7d"),
            (JobModel.posted_at >= now - timedelta(days=30), "7-30d"),
            else_=">30d",
        )
        rows = self._session.execute(select(bucket, func.count()).group_by(bucket)).all()
        return {str(key): int(count) for key, count in rows}

    def _where_clauses(self, filters: JobFilter) -> list[sa.ColumnElement[bool]]:
        clauses: list[sa.ColumnElement[bool]] = []
        if filters.source is not None:
            clauses.append(JobModel.source == filters.source.value)
        clauses.extend(_categorical_clauses(filters))
        if filters.remote_only is True:
            clauses.append(JobModel.remote.is_(True))
        if filters.min_match_score is not None:
            clauses.append(JobModel.match_score >= filters.min_match_score)
        if filters.max_age_days is not None:
            cutoff = datetime.now(UTC) - timedelta(days=filters.max_age_days)
            clauses.append(JobModel.posted_at >= cutoff)
        return clauses

    def _order_by(self, sort: JobSortOrder) -> list[sa.sql.ColumnExpressionArgument[object]]:
        posted = JobModel.posted_at.desc().nullslast()
        if sort is JobSortOrder.MATCH_SCORE_DESC:
            return [JobModel.match_score.desc().nullslast(), posted, JobModel.id.desc()]
        if sort is JobSortOrder.MATCH_SCORE_ASC:
            return [JobModel.match_score.asc().nullslast(), posted, JobModel.id.desc()]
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
            match_score=model.match_score,
            requirements=_requirements_from_json(model.requirements),
            filter_result=JobFilterResult(model.filter_result),
            created_at=model.created_at,
        )


class SqlAlchemyApplicationRepository:
    """Application persistence."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def list_by(
        self,
        *,
        status: ApplicationStatus | None,
        job_id: JobId | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Application], int]:
        clauses: list[sa.ColumnElement[bool]] = []
        if status is not None:
            clauses.append(ApplicationModel.status == status.value)
        if job_id is not None:
            clauses.append(ApplicationModel.job_id == int(job_id))
        total = self._session.scalar(
            select(func.count()).select_from(ApplicationModel).where(*clauses)
        )
        stmt = (
            select(ApplicationModel)
            .where(*clauses)
            .order_by(ApplicationModel.created_at.desc(), ApplicationModel.id.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    @retry_read
    def get(self, application_id: ApplicationId) -> Application | None:
        row = self._session.get(ApplicationModel, int(application_id))
        return self._to_domain(row) if row is not None else None

    @retry_read
    def get_by_job(self, job_id: JobId) -> Application | None:
        row = self._session.scalars(
            select(ApplicationModel).where(ApplicationModel.job_id == int(job_id)).limit(1)
        ).first()
        return self._to_domain(row) if row is not None else None

    def add(self, draft: ApplicationDraft, portfolio_id: PortfolioId) -> Application:
        model = ApplicationModel(
            job_id=int(draft.job_id),
            portfolio_id=int(portfolio_id),
            status=draft.status.value,
            notes=draft.notes,
            applied_at=draft.applied_at,
        )
        self._session.add(model)
        try:
            with self._session.begin_nested():
                self._session.flush()
        except IntegrityError as exc:
            if isinstance(exc.orig, UniqueViolation):
                raise DuplicateJobError("job already has an application") from exc
            raise
        return self._to_domain(model)

    def update(self, application_id: ApplicationId, patch: ApplicationPatch) -> Application | None:
        model = self._session.get(ApplicationModel, int(application_id))
        if model is None:
            return None
        if patch.status is not None and patch.status.value != model.status:
            model.status = patch.status.value
            model.status_changed_at = datetime.now(UTC)
        if patch.notes is not None:
            model.notes = patch.notes
        if patch.applied_at is not None:
            model.applied_at = patch.applied_at
        self._session.flush()
        return self._to_domain(model)

    @staticmethod
    def _to_domain(model: ApplicationModel) -> Application:
        return Application(
            id=ApplicationId(model.id),
            job_id=JobId(model.job_id),
            portfolio_id=PortfolioId(model.portfolio_id),
            status=ApplicationStatus(model.status),
            notes=model.notes,
            applied_at=model.applied_at,
            status_changed_at=model.status_changed_at,
            created_at=model.created_at,
        )


class SqlAlchemyPortfolioRepository:
    """Singleton portfolio persistence (one JSONB document)."""

    SINGLETON_KEY = "default"

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def get(self) -> Portfolio | None:
        row = self._session.scalars(
            select(PortfolioModel).where(PortfolioModel.singleton_key == self.SINGLETON_KEY)
        ).first()
        return self._to_domain(row) if row is not None else None

    def upsert(self, content: PortfolioContent) -> Portfolio:
        row = self._session.scalars(
            select(PortfolioModel).where(PortfolioModel.singleton_key == self.SINGLETON_KEY)
        ).first()
        if row is None:
            row = PortfolioModel(singleton_key=self.SINGLETON_KEY, data=content.to_dict())
            self._session.add(row)
        else:
            row.data = content.to_dict()
        try:
            with self._session.begin_nested():
                self._session.flush()
        except IntegrityError as exc:
            if isinstance(exc.orig, UniqueViolation):
                raise DuplicateJobError("portfolio already exists") from exc
            raise
        self._session.refresh(row)
        return self._to_domain(row)

    @staticmethod
    def _to_domain(model: PortfolioModel) -> Portfolio:
        content = PortfolioContent.from_dict(model.data)
        return Portfolio(
            id=PortfolioId(model.id),
            basics=content.basics,
            experience=content.experience,
            skill_groups=content.skill_groups,
            projects=content.projects,
            filters=content.filters,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

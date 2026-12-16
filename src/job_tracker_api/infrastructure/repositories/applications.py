"""Application persistence: pipeline status, notes, applied_at, follow-up, tags."""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.applications import (
    Application,
    ApplicationDraft,
    ApplicationFilter,
    ApplicationFollowUpFilter,
    ApplicationPatch,
    ApplicationStatus,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    JobId,
    PortfolioId,
)
from job_tracker_api.infrastructure.models import ApplicationModel
from job_tracker_api.infrastructure.repositories._common import flush_translating_errors
from job_tracker_api.infrastructure.resilience import retry_read


class SqlAlchemyApplicationRepository:
    """Application persistence."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def list_by(
        self,
        *,
        filters: ApplicationFilter,
        limit: int,
        offset: int,
    ) -> tuple[list[Application], int]:
        clauses = self._where_clauses(filters)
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

    @retry_read
    def list_by_job_ids(self, job_ids: tuple[JobId, ...]) -> dict[JobId, Application]:
        if not job_ids:
            return {}
        stmt = select(ApplicationModel).where(
            ApplicationModel.job_id.in_([int(j) for j in job_ids])
        )
        rows = self._session.scalars(stmt).all()
        return {JobId(row.job_id): self._to_domain(row) for row in rows}

    @retry_read
    def list_by_ids(self, ids: tuple[ApplicationId, ...]) -> list[Application]:
        if not ids:
            return []
        stmt = select(ApplicationModel).where(ApplicationModel.id.in_([int(i) for i in ids]))
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows]

    @retry_read
    def list_follow_ups(self, start: datetime, end: datetime) -> list[Application]:
        stmt = (
            select(ApplicationModel)
            .where(
                ApplicationModel.follow_up_at.is_not(None),
                ApplicationModel.follow_up_at >= start,
                ApplicationModel.follow_up_at < end,
            )
            .order_by(ApplicationModel.follow_up_at.asc(), ApplicationModel.id.asc())
        )
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows]

    def add(self, draft: ApplicationDraft, portfolio_id: PortfolioId) -> Application:
        model = ApplicationModel(
            job_id=int(draft.job_id),
            portfolio_id=int(portfolio_id),
            status=draft.status.value,
            notes=draft.notes,
            applied_at=draft.applied_at,
            follow_up_at=draft.follow_up_at,
            tags=list(draft.tags),
        )
        self._session.add(model)
        flush_translating_errors(self._session, duplicate_message="job already has an application")
        return self._to_domain(model)

    @staticmethod
    def _apply_status(model: ApplicationModel, patch: ApplicationPatch) -> None:
        if patch.status is not None and patch.status.value != model.status:
            model.status = patch.status.value
            model.status_changed_at = datetime.now(UTC)

    @staticmethod
    def _apply_follow_up(model: ApplicationModel, patch: ApplicationPatch) -> None:
        if patch.clear_follow_up:
            model.follow_up_at = None
        elif patch.follow_up_at is not None:
            model.follow_up_at = patch.follow_up_at

    def update(self, application_id: ApplicationId, patch: ApplicationPatch) -> Application | None:
        model = self._session.get(ApplicationModel, int(application_id))
        if model is None:
            return None
        self._apply_status(model, patch)
        if patch.notes is not None:
            model.notes = patch.notes
        if patch.applied_at is not None:
            model.applied_at = patch.applied_at
        self._apply_follow_up(model, patch)
        if patch.tags is not None:
            model.tags = list(patch.tags)
        model.updated_at = datetime.now(UTC)
        self._session.flush()
        return self._to_domain(model)

    @staticmethod
    def _where_clauses(filters: ApplicationFilter) -> list[sa.ColumnElement[bool]]:
        clauses: list[sa.ColumnElement[bool]] = []
        if filters.status is not None:
            clauses.append(ApplicationModel.status == filters.status.value)
        if filters.job_id is not None:
            clauses.append(ApplicationModel.job_id == int(filters.job_id))
        if filters.tag is not None:
            clauses.append(ApplicationModel.tags.contains([filters.tag]))
        if filters.follow_up is ApplicationFollowUpFilter.DUE:
            now = datetime.now(UTC)
            clauses.append(ApplicationModel.follow_up_at.is_not(None))
            clauses.append(ApplicationModel.follow_up_at <= now)
        elif filters.follow_up is ApplicationFollowUpFilter.UPCOMING:
            now = datetime.now(UTC)
            clauses.append(ApplicationModel.follow_up_at.is_not(None))
            clauses.append(ApplicationModel.follow_up_at > now)
        return clauses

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
            updated_at=model.updated_at,
            follow_up_at=model.follow_up_at,
            tags=tuple(model.tags or ()),
        )

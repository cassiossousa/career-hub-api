"""Application persistence: pipeline status, notes, applied_at."""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.applications import (
    Application,
    ApplicationDraft,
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
        flush_translating_errors(self._session, duplicate_message="job already has an application")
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

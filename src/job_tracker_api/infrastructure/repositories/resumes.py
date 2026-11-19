"""Resume persistence: one JSONB document per application."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.resumes import Resume, ResumeContent
from job_tracker_api.domain.validation import (
    ApplicationId,
    ResumeId,
)
from job_tracker_api.infrastructure.models import ResumeModel
from job_tracker_api.infrastructure.repositories._common import flush_translating_errors
from job_tracker_api.infrastructure.resilience import retry_read


class SqlAlchemyResumeRepository:
    """Resume persistence: one JSONB document per application."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def get(self, resume_id: ResumeId) -> Resume | None:
        row = self._session.get(ResumeModel, int(resume_id))
        return self._to_domain(row) if row is not None else None

    @retry_read
    def get_by_application(self, application_id: ApplicationId) -> Resume | None:
        row = self._session.scalars(
            select(ResumeModel).where(ResumeModel.application_id == int(application_id)).limit(1)
        ).first()
        return self._to_domain(row) if row is not None else None

    @retry_read
    def list(self, *, limit: int, offset: int) -> tuple[list[Resume], int]:
        total = self._session.scalar(select(func.count()).select_from(ResumeModel))
        stmt = (
            select(ResumeModel)
            .order_by(ResumeModel.created_at.desc(), ResumeModel.id.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    def upsert_for_application(
        self,
        application_id: ApplicationId,
        content: ResumeContent,
        *,
        submitted: bool,
    ) -> Resume:
        row = self._session.scalars(
            select(ResumeModel).where(ResumeModel.application_id == int(application_id)).limit(1)
        ).first()
        if row is None:
            row = ResumeModel(
                application_id=int(application_id),
                data=content.to_dict(),
                submitted_at=datetime.now(UTC) if submitted else None,
            )
            self._session.add(row)
        else:
            row.data = content.to_dict()
            if submitted and row.submitted_at is None:
                row.submitted_at = datetime.now(UTC)
        flush_translating_errors(
            self._session, duplicate_message="application already has a resume"
        )
        self._session.refresh(row)
        return self._to_domain(row)

    def mark_submitted(self, application_id: ApplicationId) -> None:
        row = self._session.scalars(
            select(ResumeModel).where(ResumeModel.application_id == int(application_id)).limit(1)
        ).first()
        if row is not None and row.submitted_at is None:
            row.submitted_at = datetime.now(UTC)
            self._session.flush()

    @staticmethod
    def _to_domain(model: ResumeModel) -> Resume:
        return Resume(
            id=ResumeId(model.id),
            application_id=ApplicationId(model.application_id),
            content=ResumeContent.from_dict(model.data),
            submitted_at=model.submitted_at,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

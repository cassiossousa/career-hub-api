"""Cover letter persistence (one row per application)."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from job_tracker_api.domain.cover_letters import CoverLetter, CoverLetterDraft
from job_tracker_api.domain.validation import ApplicationId, CoverLetterId
from job_tracker_api.infrastructure.models import CoverLetterModel
from job_tracker_api.infrastructure.resilience import retry_read


class SqlAlchemyCoverLetterRepository:
    """Upsert-by-application persistence for cover letters."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def get_by_application(self, application_id: ApplicationId) -> CoverLetter | None:
        row = self._session.scalar(
            select(CoverLetterModel).where(CoverLetterModel.application_id == int(application_id))
        )
        return self._to_domain(row) if row is not None else None

    def upsert(self, draft: CoverLetterDraft) -> CoverLetter:
        stmt = (
            pg_insert(CoverLetterModel)
            .values(
                application_id=int(draft.application_id),
                locale=draft.locale,
                subject=draft.subject,
                body_text=draft.body_text,
                updated_at=datetime.now(UTC),
            )
            .on_conflict_do_update(
                index_elements=["application_id"],
                set_={
                    "locale": draft.locale,
                    "subject": draft.subject,
                    "body_text": draft.body_text,
                    "updated_at": datetime.now(UTC),
                },
            )
            .returning(CoverLetterModel)
        )
        row = self._session.execute(stmt).scalar_one()
        self._session.flush()
        return self._to_domain(row)

    def delete(self, application_id: ApplicationId) -> bool:
        row = self._session.scalar(
            select(CoverLetterModel).where(CoverLetterModel.application_id == int(application_id))
        )
        if row is None:
            return False
        self._session.delete(row)
        self._session.flush()
        return True

    @staticmethod
    def _to_domain(model: CoverLetterModel) -> CoverLetter:
        return CoverLetter(
            id=CoverLetterId(model.id),
            application_id=ApplicationId(model.application_id),
            locale=model.locale,
            subject=model.subject,
            body_text=model.body_text,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

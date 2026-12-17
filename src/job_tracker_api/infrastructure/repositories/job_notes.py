"""Job-note persistence: CRUD scoped to the job aggregate."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from job_tracker_api.domain.job_notes import JobNote, JobNoteDraft
from job_tracker_api.domain.validation import JobId, JobNoteId
from job_tracker_api.infrastructure.models import JobNoteModel
from job_tracker_api.infrastructure.repositories._common import flush_translating_errors
from job_tracker_api.infrastructure.resilience import retry_read


class SqlAlchemyJobNoteRepository:
    """Job-note persistence backed by the ``job_notes`` table."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, draft: JobNoteDraft) -> JobNote:
        model = JobNoteModel(job_id=int(draft.job_id), body=draft.body)
        self._session.add(model)
        flush_translating_errors(
            self._session, constraint_message="job note violates a data constraint"
        )
        return self._to_domain(model)

    @retry_read
    def list_by_job(self, job_id: JobId) -> tuple[JobNote, ...]:
        stmt = (
            select(JobNoteModel)
            .where(JobNoteModel.job_id == int(job_id))
            .order_by(JobNoteModel.created_at, JobNoteModel.id)
        )
        rows = self._session.scalars(stmt).all()
        return tuple(self._to_domain(row) for row in rows)

    def delete(self, note_id: JobNoteId) -> bool:
        row = self._session.get(JobNoteModel, int(note_id))
        if row is None:
            return False
        self._session.delete(row)
        flush_translating_errors(
            self._session, constraint_message="job note delete violates a data constraint"
        )
        return True

    @staticmethod
    def _to_domain(model: JobNoteModel) -> JobNote:
        return JobNote(
            id=JobNoteId(model.id),
            job_id=JobId(model.job_id),
            body=model.body,
            created_at=model.created_at,
        )

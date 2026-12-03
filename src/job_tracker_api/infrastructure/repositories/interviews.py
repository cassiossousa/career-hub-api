"""Interview persistence: scheduled rounds per application."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.interviews import (
    Interview,
    InterviewDraft,
    InterviewMode,
    InterviewOutcome,
    InterviewPatch,
)
from job_tracker_api.domain.validation import ApplicationId, InterviewId
from job_tracker_api.infrastructure.models import InterviewModel
from job_tracker_api.infrastructure.resilience import retry_read


class SqlAlchemyInterviewRepository:
    """Interview persistence."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def list_by_application(
        self, application_id: ApplicationId, *, limit: int, offset: int
    ) -> tuple[list[Interview], int]:
        clauses = [InterviewModel.application_id == int(application_id)]
        total = self._session.scalar(
            select(func.count()).select_from(InterviewModel).where(*clauses)
        )
        stmt = (
            select(InterviewModel)
            .where(*clauses)
            .order_by(InterviewModel.scheduled_at.asc(), InterviewModel.id.asc())
            .limit(limit)
            .offset(offset)
        )
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    @retry_read
    def list_in_range(self, start: datetime, end: datetime, *, limit: int) -> list[Interview]:
        stmt = (
            select(InterviewModel)
            .where(
                InterviewModel.scheduled_at >= start,
                InterviewModel.scheduled_at < end,
            )
            .order_by(InterviewModel.scheduled_at.asc(), InterviewModel.id.asc())
            .limit(limit)
        )
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows]

    @retry_read
    def get(self, interview_id: InterviewId) -> Interview | None:
        row = self._session.get(InterviewModel, int(interview_id))
        return self._to_domain(row) if row is not None else None

    def add(self, draft: InterviewDraft) -> Interview:
        model = InterviewModel(
            application_id=int(draft.application_id),
            scheduled_at=draft.scheduled_at,
            duration_minutes=draft.duration_minutes,
            mode=draft.mode.value,
            outcome=draft.outcome.value,
            round_label=draft.round_label,
            location=draft.location,
            notes=draft.notes,
        )
        self._session.add(model)
        self._session.flush()
        return self._to_domain(model)

    def update(self, interview_id: InterviewId, patch: InterviewPatch) -> Interview | None:
        model = self._session.get(InterviewModel, int(interview_id))
        if model is None:
            return None
        self._apply_patch(model, patch)
        model.updated_at = datetime.now(UTC)
        self._session.flush()
        return self._to_domain(model)

    @staticmethod
    def _apply_patch(model: InterviewModel, patch: InterviewPatch) -> None:
        if patch.scheduled_at is not None:
            model.scheduled_at = patch.scheduled_at
        if patch.clear_duration:
            model.duration_minutes = None
        elif patch.duration_minutes is not None:
            model.duration_minutes = patch.duration_minutes
        if patch.mode is not None:
            model.mode = patch.mode.value
        if patch.outcome is not None:
            model.outcome = patch.outcome.value
        SqlAlchemyInterviewRepository._apply_text_fields(model, patch)

    @staticmethod
    def _apply_text_field(model: InterviewModel, attr: str, clear: bool, value: str | None) -> None:
        if clear:
            setattr(model, attr, None)
        elif value is not None:
            setattr(model, attr, value)

    @classmethod
    def _apply_text_fields(cls, model: InterviewModel, patch: InterviewPatch) -> None:
        cls._apply_text_field(model, "round_label", patch.clear_round_label, patch.round_label)
        cls._apply_text_field(model, "location", patch.clear_location, patch.location)
        cls._apply_text_field(model, "notes", patch.clear_notes, patch.notes)

    def delete(self, interview_id: InterviewId) -> bool:
        model = self._session.get(InterviewModel, int(interview_id))
        if model is None:
            return False
        self._session.delete(model)
        self._session.flush()
        return True

    @staticmethod
    def _to_domain(model: InterviewModel) -> Interview:
        return Interview(
            id=InterviewId(model.id),
            application_id=ApplicationId(model.application_id),
            scheduled_at=model.scheduled_at,
            duration_minutes=model.duration_minutes,
            mode=InterviewMode(model.mode),
            outcome=InterviewOutcome(model.outcome),
            round_label=model.round_label,
            location=model.location,
            notes=model.notes,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

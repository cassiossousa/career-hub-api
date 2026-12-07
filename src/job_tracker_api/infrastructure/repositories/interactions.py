"""Interaction persistence: logged recruiter conversations/interviews."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.interactions import (
    Interaction,
    InteractionChannel,
    InteractionDraft,
    InteractionKind,
    InteractionOutcome,
    InteractionPatch,
    InteractionQuery,
    InteractionSort,
    ResumeKind,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    ContactId,
    InteractionId,
    ResumeId,
)
from job_tracker_api.infrastructure.models import InteractionModel
from job_tracker_api.infrastructure.repositories._job_rows import escape_like
from job_tracker_api.infrastructure.resilience import retry_read


class SqlAlchemyInteractionRepository:
    """Interaction persistence."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def list_filtered(self, query: InteractionQuery) -> tuple[list[Interaction], int]:
        clauses = self._filter_clauses(query)
        total = self._session.scalar(
            select(func.count()).select_from(InteractionModel).where(*clauses)
        )
        stmt = (
            select(InteractionModel)
            .where(*clauses)
            .order_by(*self._ordering(query.sort))
            .limit(query.limit)
            .offset(query.offset)
        )
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    @staticmethod
    def _filter_clauses(query: InteractionQuery) -> list[sa.ColumnElement[bool]]:
        clauses: list[sa.ColumnElement[bool]] = []
        if query.kind is not None:
            clauses.append(InteractionModel.kind == query.kind.value)
        if query.channel is not None:
            clauses.append(InteractionModel.channel == query.channel.value)
        if query.outcome is not None:
            clauses.append(InteractionModel.outcome == query.outcome.value)
        if query.contact_id is not None:
            clauses.append(InteractionModel.contact_id == int(query.contact_id))
        if query.application_id is not None:
            clauses.append(InteractionModel.application_id == int(query.application_id))
        if query.occurred_from is not None:
            clauses.append(InteractionModel.occurred_on >= query.occurred_from)
        if query.occurred_to is not None:
            clauses.append(InteractionModel.occurred_on <= query.occurred_to)
        if query.q is not None:
            pattern = f"%{escape_like(query.q)}%"
            clauses.append(
                or_(
                    InteractionModel.company.ilike(pattern, escape="\\"),
                    InteractionModel.role.ilike(pattern, escape="\\"),
                )
            )
        return clauses

    @staticmethod
    def _ordering(sort: InteractionSort) -> list[sa.sql.ColumnExpressionArgument[object]]:
        if sort is InteractionSort.OCCURRED_ASC:
            return [
                InteractionModel.occurred_on.asc(),
                InteractionModel.occurred_at.asc().nulls_last(),
                InteractionModel.id.asc(),
            ]
        return [
            InteractionModel.occurred_on.desc(),
            InteractionModel.occurred_at.desc().nulls_last(),
            InteractionModel.id.desc(),
        ]

    @retry_read
    def get(self, interaction_id: InteractionId) -> Interaction | None:
        row = self._session.get(InteractionModel, int(interaction_id))
        return self._to_domain(row) if row is not None else None

    def add(self, draft: InteractionDraft) -> Interaction:
        model = InteractionModel(
            occurred_on=draft.occurred_on,
            occurred_at=draft.occurred_at,
            kind=draft.kind.value,
            channel=draft.channel.value if draft.channel is not None else None,
            outcome=draft.outcome.value if draft.outcome is not None else None,
            contact_id=int(draft.contact_id) if draft.contact_id is not None else None,
            application_id=(
                int(draft.application_id) if draft.application_id is not None else None
            ),
            company=draft.company,
            role=draft.role,
            salary_min=draft.salary_min,
            salary_max=draft.salary_max,
            salary_currency=draft.salary_currency,
            resume_kind=draft.resume_kind.value if draft.resume_kind is not None else None,
            resume_ref=draft.resume_ref,
            resume_id=int(draft.resume_id) if draft.resume_id is not None else None,
            notes=draft.notes,
            transcript=draft.transcript,
            tags=list(draft.tags),
        )
        self._session.add(model)
        self._session.flush()
        return self._to_domain(model)

    def update(self, interaction_id: InteractionId, patch: InteractionPatch) -> Interaction | None:
        model = self._session.get(InteractionModel, int(interaction_id))
        if model is None:
            return None
        self._apply_patch(model, patch)
        model.updated_at = datetime.now(UTC)
        self._session.flush()
        return self._to_domain(model)

    @staticmethod
    def _apply_enum(model: InteractionModel, attr: str, clear: bool, value: StrEnum | None) -> None:
        if clear:
            setattr(model, attr, None)
        elif value is not None:
            setattr(model, attr, value.value)

    @staticmethod
    def _apply_id(model: InteractionModel, attr: str, clear: bool, value: int | None) -> None:
        if clear:
            setattr(model, attr, None)
        elif value is not None:
            setattr(model, attr, int(value))

    @staticmethod
    def _apply_text(model: InteractionModel, attr: str, clear: bool, value: str | None) -> None:
        if clear:
            setattr(model, attr, None)
        elif value is not None:
            setattr(model, attr, value)

    def _apply_patch(self, model: InteractionModel, patch: InteractionPatch) -> None:
        if patch.occurred_on is not None:
            model.occurred_on = patch.occurred_on
        if patch.clear_occurred_at:
            model.occurred_at = None
        elif patch.occurred_at is not None:
            model.occurred_at = patch.occurred_at
        if patch.kind is not None:
            model.kind = patch.kind.value
        self._apply_enum(model, "channel", patch.clear_channel, patch.channel)
        self._apply_enum(model, "outcome", patch.clear_outcome, patch.outcome)
        self._apply_id(model, "contact_id", patch.clear_contact_id, patch.contact_id)
        self._apply_id(model, "application_id", patch.clear_application_id, patch.application_id)
        self._apply_text(model, "company", patch.clear_company, patch.company)
        self._apply_text(model, "role", patch.clear_role, patch.role)
        self._apply_int(model, "salary_min", patch.clear_salary_min, patch.salary_min)
        self._apply_int(model, "salary_max", patch.clear_salary_max, patch.salary_max)
        self._apply_text(
            model, "salary_currency", patch.clear_salary_currency, patch.salary_currency
        )
        self._apply_enum(model, "resume_kind", patch.clear_resume_kind, patch.resume_kind)
        self._apply_text(model, "resume_ref", patch.clear_resume_ref, patch.resume_ref)
        self._apply_id(model, "resume_id", patch.clear_resume_id, patch.resume_id)
        self._apply_text(model, "notes", patch.clear_notes, patch.notes)
        self._apply_text(model, "transcript", patch.clear_transcript, patch.transcript)
        if patch.tags is not None:
            model.tags = list(patch.tags)

    @staticmethod
    def _apply_int(model: InteractionModel, attr: str, clear: bool, value: int | None) -> None:
        if clear:
            setattr(model, attr, None)
        elif value is not None:
            setattr(model, attr, value)

    @retry_read
    def list_in_range(self, start: datetime, end: datetime, *, limit: int) -> list[Interaction]:
        day_start = start.date()
        day_end = end.date()
        stmt = (
            select(InteractionModel)
            .where(
                or_(
                    sa.and_(
                        InteractionModel.occurred_at.is_not(None),
                        InteractionModel.occurred_at >= start,
                        InteractionModel.occurred_at < end,
                    ),
                    sa.and_(
                        InteractionModel.occurred_at.is_(None),
                        InteractionModel.occurred_on >= day_start,
                        InteractionModel.occurred_on < day_end,
                    ),
                )
            )
            .order_by(InteractionModel.occurred_on.asc(), InteractionModel.id.asc())
            .limit(limit)
        )
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows]

    def delete(self, interaction_id: InteractionId) -> bool:
        model = self._session.get(InteractionModel, int(interaction_id))
        if model is None:
            return False
        self._session.delete(model)
        self._session.flush()
        return True

    @staticmethod
    def _to_domain(model: InteractionModel) -> Interaction:
        return Interaction(
            id=InteractionId(model.id),
            occurred_on=model.occurred_on,
            kind=InteractionKind(model.kind),
            occurred_at=model.occurred_at,
            channel=InteractionChannel(model.channel) if model.channel is not None else None,
            outcome=InteractionOutcome(model.outcome) if model.outcome is not None else None,
            contact_id=ContactId(model.contact_id) if model.contact_id is not None else None,
            application_id=(
                ApplicationId(model.application_id) if model.application_id is not None else None
            ),
            company=model.company,
            role=model.role,
            salary_min=model.salary_min,
            salary_max=model.salary_max,
            salary_currency=model.salary_currency,
            resume_kind=ResumeKind(model.resume_kind) if model.resume_kind is not None else None,
            resume_ref=model.resume_ref,
            resume_id=ResumeId(model.resume_id) if model.resume_id is not None else None,
            notes=model.notes,
            transcript=model.transcript,
            tags=tuple(model.tags),
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

"""Touchpoint persistence: logged recruiter conversations/interviews."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.touchpoints import (
    ResumeKind,
    Touchpoint,
    TouchpointChannel,
    TouchpointDraft,
    TouchpointKind,
    TouchpointOutcome,
    TouchpointPatch,
    TouchpointQuery,
    TouchpointSort,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    ContactId,
    ResumeId,
    TouchpointId,
)
from job_tracker_api.infrastructure.models import TouchpointModel
from job_tracker_api.infrastructure.repositories._job_rows import escape_like
from job_tracker_api.infrastructure.resilience import retry_read


def _enum_or_none(value: StrEnum | None) -> str | None:
    return value.value if value is not None else None


def _opt_int(value: int | None) -> int | None:
    return int(value) if value is not None else None


def _to_enum[EnumT: StrEnum](value: str | None, enum: type[EnumT]) -> EnumT | None:
    return enum(value) if value is not None else None


def _to_id[IdT](value: int | None, ctor: Callable[[int], IdT]) -> IdT | None:
    return ctor(value) if value is not None else None


class SqlAlchemyTouchpointRepository:
    """Touchpoint persistence."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def list_filtered(self, query: TouchpointQuery) -> tuple[list[Touchpoint], int]:
        clauses = self._filter_clauses(query)
        total = self._session.scalar(
            select(func.count()).select_from(TouchpointModel).where(*clauses)
        )
        stmt = (
            select(TouchpointModel)
            .where(*clauses)
            .order_by(*self._ordering(query.sort))
            .limit(query.limit)
            .offset(query.offset)
        )
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    @staticmethod
    def _enum_clauses(query: TouchpointQuery) -> list[sa.ColumnElement[bool]]:
        clauses: list[sa.ColumnElement[bool]] = []
        if query.kind is not None:
            clauses.append(TouchpointModel.kind == query.kind.value)
        if query.channel is not None:
            clauses.append(TouchpointModel.channel == query.channel.value)
        if query.outcome is not None:
            clauses.append(TouchpointModel.outcome == query.outcome.value)
        return clauses

    @staticmethod
    def _link_clauses(query: TouchpointQuery) -> list[sa.ColumnElement[bool]]:
        clauses: list[sa.ColumnElement[bool]] = []
        if query.contact_id is not None:
            clauses.append(TouchpointModel.contact_id == int(query.contact_id))
        if query.application_id is not None:
            clauses.append(TouchpointModel.application_id == int(query.application_id))
        return clauses

    @staticmethod
    def _window_clauses(query: TouchpointQuery) -> list[sa.ColumnElement[bool]]:
        clauses: list[sa.ColumnElement[bool]] = []
        if query.occurred_from is not None:
            clauses.append(TouchpointModel.occurred_on >= query.occurred_from)
        if query.occurred_to is not None:
            clauses.append(TouchpointModel.occurred_on <= query.occurred_to)
        if query.q is not None:
            pattern = f"%{escape_like(query.q)}%"
            clauses.append(
                or_(
                    TouchpointModel.company.ilike(pattern, escape="\\"),
                    TouchpointModel.role.ilike(pattern, escape="\\"),
                )
            )
        return clauses

    @classmethod
    def _filter_clauses(cls, query: TouchpointQuery) -> list[sa.ColumnElement[bool]]:
        return cls._enum_clauses(query) + cls._link_clauses(query) + cls._window_clauses(query)

    @staticmethod
    def _ordering(sort: TouchpointSort) -> list[sa.sql.ColumnExpressionArgument[object]]:
        if sort is TouchpointSort.OCCURRED_ASC:
            return [
                TouchpointModel.occurred_on.asc(),
                TouchpointModel.occurred_at.asc().nulls_last(),
                TouchpointModel.id.asc(),
            ]
        return [
            TouchpointModel.occurred_on.desc(),
            TouchpointModel.occurred_at.desc().nulls_last(),
            TouchpointModel.id.desc(),
        ]

    @retry_read
    def get(self, touchpoint_id: TouchpointId) -> Touchpoint | None:
        row = self._session.get(TouchpointModel, int(touchpoint_id))
        return self._to_domain(row) if row is not None else None

    def add(self, draft: TouchpointDraft) -> Touchpoint:
        model = TouchpointModel(
            occurred_on=draft.occurred_on,
            occurred_at=draft.occurred_at,
            kind=draft.kind.value,
            channel=_enum_or_none(draft.channel),
            outcome=_enum_or_none(draft.outcome),
            contact_id=_opt_int(draft.contact_id),
            application_id=_opt_int(draft.application_id),
            company=draft.company,
            role=draft.role,
            salary_min=draft.salary_min,
            salary_max=draft.salary_max,
            salary_currency=draft.salary_currency,
            resume_kind=_enum_or_none(draft.resume_kind),
            resume_ref=draft.resume_ref,
            resume_id=_opt_int(draft.resume_id),
            notes=draft.notes,
            transcript=draft.transcript,
            tags=list(draft.tags),
        )
        self._session.add(model)
        self._session.flush()
        return self._to_domain(model)

    def update(self, touchpoint_id: TouchpointId, patch: TouchpointPatch) -> Touchpoint | None:
        model = self._session.get(TouchpointModel, int(touchpoint_id))
        if model is None:
            return None
        self._apply_patch(model, patch)
        model.updated_at = datetime.now(UTC)
        self._session.flush()
        return self._to_domain(model)

    @staticmethod
    def _apply_enum(model: TouchpointModel, attr: str, clear: bool, value: StrEnum | None) -> None:
        if clear:
            setattr(model, attr, None)
        elif value is not None:
            setattr(model, attr, value.value)

    @staticmethod
    def _apply_id(model: TouchpointModel, attr: str, clear: bool, value: int | None) -> None:
        if clear:
            setattr(model, attr, None)
        elif value is not None:
            setattr(model, attr, int(value))

    @staticmethod
    def _apply_text(model: TouchpointModel, attr: str, clear: bool, value: str | None) -> None:
        if clear:
            setattr(model, attr, None)
        elif value is not None:
            setattr(model, attr, value)

    def _apply_patch(self, model: TouchpointModel, patch: TouchpointPatch) -> None:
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
    def _apply_int(model: TouchpointModel, attr: str, clear: bool, value: int | None) -> None:
        if clear:
            setattr(model, attr, None)
        elif value is not None:
            setattr(model, attr, value)

    @retry_read
    def list_in_range(self, start: datetime, end: datetime, *, limit: int) -> list[Touchpoint]:
        day_start = start.date()
        day_end = end.date()
        stmt = (
            select(TouchpointModel)
            .where(
                or_(
                    sa.and_(
                        TouchpointModel.occurred_at.is_not(None),
                        TouchpointModel.occurred_at >= start,
                        TouchpointModel.occurred_at < end,
                    ),
                    sa.and_(
                        TouchpointModel.occurred_at.is_(None),
                        TouchpointModel.occurred_on >= day_start,
                        TouchpointModel.occurred_on < day_end,
                    ),
                )
            )
            .order_by(TouchpointModel.occurred_on.asc(), TouchpointModel.id.asc())
            .limit(limit)
        )
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows]

    def delete(self, touchpoint_id: TouchpointId) -> bool:
        model = self._session.get(TouchpointModel, int(touchpoint_id))
        if model is None:
            return False
        self._session.delete(model)
        self._session.flush()
        return True

    @staticmethod
    def _to_domain(model: TouchpointModel) -> Touchpoint:
        return Touchpoint(
            id=TouchpointId(model.id),
            occurred_on=model.occurred_on,
            kind=TouchpointKind(model.kind),
            occurred_at=model.occurred_at,
            channel=_to_enum(model.channel, TouchpointChannel),
            outcome=_to_enum(model.outcome, TouchpointOutcome),
            contact_id=_to_id(model.contact_id, ContactId),
            application_id=_to_id(model.application_id, ApplicationId),
            company=model.company,
            role=model.role,
            salary_min=model.salary_min,
            salary_max=model.salary_max,
            salary_currency=model.salary_currency,
            resume_kind=_to_enum(model.resume_kind, ResumeKind),
            resume_ref=model.resume_ref,
            resume_id=_to_id(model.resume_id, ResumeId),
            notes=model.notes,
            transcript=model.transcript,
            tags=tuple(model.tags),
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

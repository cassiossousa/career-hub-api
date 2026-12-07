"""Row <-> domain mapping helpers for touchpoint persistence."""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum

from job_tracker_api.domain.touchpoints import (
    ResumeKind,
    Touchpoint,
    TouchpointChannel,
    TouchpointKind,
    TouchpointOutcome,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    ContactId,
    ResumeId,
    TouchpointId,
)
from job_tracker_api.infrastructure.models import TouchpointModel


def enum_or_none(value: StrEnum | None) -> str | None:
    return value.value if value is not None else None


def opt_int(value: int | None) -> int | None:
    return int(value) if value is not None else None


def to_enum[EnumT: StrEnum](value: str | None, enum: type[EnumT]) -> EnumT | None:
    return enum(value) if value is not None else None


def to_id[IdT](value: int | None, ctor: Callable[[int], IdT]) -> IdT | None:
    return ctor(value) if value is not None else None


def touchpoint_to_domain(model: TouchpointModel) -> Touchpoint:
    return Touchpoint(
        id=TouchpointId(model.id),
        occurred_on=model.occurred_on,
        kind=TouchpointKind(model.kind),
        occurred_at=model.occurred_at,
        channel=to_enum(model.channel, TouchpointChannel),
        outcome=to_enum(model.outcome, TouchpointOutcome),
        contact_id=to_id(model.contact_id, ContactId),
        application_id=to_id(model.application_id, ApplicationId),
        company=model.company,
        role=model.role,
        salary_min=model.salary_min,
        salary_max=model.salary_max,
        salary_currency=model.salary_currency,
        resume_kind=to_enum(model.resume_kind, ResumeKind),
        resume_ref=model.resume_ref,
        resume_id=to_id(model.resume_id, ResumeId),
        notes=model.notes,
        transcript=model.transcript,
        tags=tuple(model.tags),
        created_at=model.created_at,
        updated_at=model.updated_at,
    )

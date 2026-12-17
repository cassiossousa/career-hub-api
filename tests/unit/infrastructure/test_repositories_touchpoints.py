"""Unit tests for touchpoint repository row mappers and scalar coercions."""

from __future__ import annotations

from datetime import UTC, date, datetime

from job_tracker_api.domain.touchpoints import (
    TouchpointChannel,
    TouchpointKind,
    TouchpointOutcome,
)
from job_tracker_api.domain.validation import ApplicationId, ContactId, ResumeId, TouchpointId
from job_tracker_api.infrastructure.models.touchpoints import TouchpointModel
from job_tracker_api.infrastructure.repositories.touchpoints import (
    enum_or_none,
    opt_int,
    to_enum,
    to_id,
    touchpoint_to_domain,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


class TestScalarCoercions:
    def test_enum_or_none(self) -> None:
        assert enum_or_none(TouchpointChannel.VIDEO) == "video"
        assert enum_or_none(None) is None

    def test_opt_int(self) -> None:
        assert opt_int(7) == 7
        assert opt_int(None) is None

    def test_to_enum(self) -> None:
        assert to_enum("video", TouchpointChannel) is TouchpointChannel.VIDEO
        assert to_enum(None, TouchpointChannel) is None

    def test_to_id(self) -> None:
        assert to_id(3, TouchpointId) == TouchpointId(3)
        assert to_id(None, TouchpointId) is None


def _model(**overrides: object) -> TouchpointModel:
    base: dict[str, object] = {
        "id": 11,
        "occurred_on": date(2026, 1, 5),
        "occurred_at": NOW,
        "kind": "interview",
        "channel": "video",
        "outcome": "positive",
        "contact_id": 4,
        "application_id": 9,
        "company": "Acme",
        "role": "Backend Engineer",
        "salary_min": 10000,
        "salary_max": 15000,
        "salary_currency": "BRL",
        "resume_kind": "tailored",
        "resume_ref": "resumes/1.pdf",
        "resume_id": 2,
        "notes": "went well",
        "transcript": None,
        "tags": ["onsite"],
        "created_at": NOW,
        "updated_at": NOW,
    }
    base.update(overrides)
    return TouchpointModel(**base)


class TestTouchpointToDomain:
    def test_maps_all_fields(self) -> None:
        tp = touchpoint_to_domain(_model())
        assert tp.id == TouchpointId(11)
        assert tp.occurred_on == date(2026, 1, 5)
        assert tp.occurred_at == NOW
        assert tp.kind is TouchpointKind.INTERVIEW
        assert tp.channel is TouchpointChannel.VIDEO
        assert tp.outcome is TouchpointOutcome.POSITIVE
        assert tp.contact_id == ContactId(4)
        assert tp.application_id == ApplicationId(9)
        assert tp.company == "Acme"
        assert tp.role == "Backend Engineer"
        assert tp.salary_min == 10000
        assert tp.salary_max == 15000
        assert tp.salary_currency == "BRL"
        assert tp.resume_kind == "tailored"
        assert tp.resume_ref == "resumes/1.pdf"
        assert tp.resume_id == ResumeId(2)
        assert tp.notes == "went well"
        assert tp.transcript is None
        assert tp.tags == ("onsite",)
        assert tp.created_at == NOW
        assert tp.updated_at == NOW

    def test_nullable_fields_become_none(self) -> None:
        tp = touchpoint_to_domain(
            _model(
                channel=None,
                outcome=None,
                contact_id=None,
                application_id=None,
                resume_id=None,
                salary_min=None,
                salary_max=None,
                salary_currency=None,
                resume_kind=None,
                resume_ref=None,
                notes=None,
                occurred_at=None,
            )
        )
        assert tp.channel is None
        assert tp.outcome is None
        assert tp.contact_id is None
        assert tp.application_id is None
        assert tp.resume_id is None
        assert tp.salary_min is None
        assert tp.salary_max is None
        assert tp.salary_currency is None
        assert tp.resume_kind is None
        assert tp.resume_ref is None
        assert tp.notes is None
        assert tp.occurred_at is None

    def test_optional_scalars_pass_through(self) -> None:
        tp = touchpoint_to_domain(
            _model(
                transcript="full transcript",
                tags=["a", "b"],
                occurred_on=date(2026, 2, 2),
            )
        )
        assert tp.transcript == "full transcript"
        assert tp.tags == ("a", "b")
        assert tp.occurred_on == date(2026, 2, 2)

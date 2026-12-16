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
        assert tp.kind is TouchpointKind.INTERVIEW
        assert tp.channel is TouchpointChannel.VIDEO
        assert tp.outcome is TouchpointOutcome.POSITIVE
        assert tp.contact_id == ContactId(4)
        assert tp.application_id == ApplicationId(9)
        assert tp.resume_id == ResumeId(2)
        assert tp.tags == ("onsite",)

    def test_nullable_fields_become_none(self) -> None:
        tp = touchpoint_to_domain(
            _model(channel=None, outcome=None, contact_id=None, application_id=None, resume_id=None)
        )
        assert tp.channel is None
        assert tp.outcome is None
        assert tp.contact_id is None
        assert tp.application_id is None
        assert tp.resume_id is None

"""Application event domain invariant tests."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from job_tracker_api.domain import application_events as events
from job_tracker_api.domain import validation as val


class TestApplicationEvents:
    def test_draft_validates_kind(self) -> None:
        draft = events.ApplicationEventDraft(
            application_id=val.ApplicationId(1),
            kind=events.ApplicationEventKind.STATUS_CHANGED,
            payload={"from": "saved", "to": "applied"},
        )
        assert draft.kind is events.ApplicationEventKind.STATUS_CHANGED
        with pytest.raises(ValueError, match="not a valid"):
            events.ApplicationEventKind("bogus")

    def test_entity_requires_aware_created_at(self) -> None:
        with pytest.raises(val.DomainValidationError):
            events.ApplicationEvent(
                id=val.ApplicationEventId(1),
                application_id=val.ApplicationId(2),
                kind=events.ApplicationEventKind.CREATED,
                payload={},
                created_at=datetime(2025, 1, 1),  # noqa: DTZ001
            )

    def test_entity_stores_kind(self) -> None:
        event = events.ApplicationEvent(
            id=val.ApplicationEventId(1),
            application_id=val.ApplicationId(2),
            kind=events.ApplicationEventKind.CREATED,
            payload={"status": "saved"},
            created_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        assert event.kind is events.ApplicationEventKind.CREATED

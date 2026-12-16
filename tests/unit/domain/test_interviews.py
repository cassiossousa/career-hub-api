"""Interview domain invariant tests."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from job_tracker_api.domain import interviews as iv
from job_tracker_api.domain import validation as val

AT = datetime(2026, 1, 10, 14, 0, tzinfo=UTC)


class TestInterviewDraft:
    def test_defaults(self) -> None:
        draft = iv.InterviewDraft(application_id=val.ApplicationId(1), scheduled_at=AT)
        assert draft.mode is iv.InterviewMode.VIDEO
        assert draft.outcome is iv.InterviewOutcome.PENDING
        assert draft.duration_minutes is None

    def test_requires_aware_scheduled_at(self) -> None:
        with pytest.raises(val.DomainValidationError):
            iv.InterviewDraft(
                application_id=val.ApplicationId(1),
                scheduled_at=datetime(2026, 1, 10, 14, 0),  # noqa: DTZ001
            )

    def test_duration_bounds(self) -> None:
        with pytest.raises(val.DomainValidationError):
            iv.InterviewDraft(
                application_id=val.ApplicationId(1), scheduled_at=AT, duration_minutes=0
            )
        with pytest.raises(val.DomainValidationError):
            iv.InterviewDraft(
                application_id=val.ApplicationId(1), scheduled_at=AT, duration_minutes=481
            )
        draft = iv.InterviewDraft(
            application_id=val.ApplicationId(1), scheduled_at=AT, duration_minutes=45
        )
        assert draft.duration_minutes == 45

    def test_text_fields_cleaned(self) -> None:
        draft = iv.InterviewDraft(
            application_id=val.ApplicationId(1),
            scheduled_at=AT,
            round_label="  ",
            location="  Google Meet  ",
        )
        assert draft.round_label is None
        assert draft.location == "Google Meet"

    def test_coerces_enums(self) -> None:
        with pytest.raises(ValueError, match="not a valid"):
            iv.InterviewMode("bogus")
        with pytest.raises(ValueError, match="not a valid"):
            iv.InterviewOutcome("bogus")


class TestInterviewPatch:
    def test_clear_flag_conflicts_rejected(self) -> None:
        with pytest.raises(val.DomainValidationError):
            iv.InterviewPatch(clear_location=True, location="office")
        with pytest.raises(val.DomainValidationError):
            iv.InterviewPatch(clear_duration=True, duration_minutes=30)

    def test_clear_flags_allowed_with_none(self) -> None:
        patch = iv.InterviewPatch(clear_location=True, clear_notes=True)
        assert patch.clear_location
        assert patch.clear_notes

    def test_scheduled_at_must_be_aware(self) -> None:
        with pytest.raises(val.DomainValidationError):
            iv.InterviewPatch(scheduled_at=datetime(2026, 1, 10))  # noqa: DTZ001


class TestInterviewEntity:
    def test_requires_aware_timestamps(self) -> None:
        with pytest.raises(val.DomainValidationError):
            iv.Interview(
                id=val.InterviewId(1),
                application_id=val.ApplicationId(2),
                scheduled_at=AT,
                duration_minutes=60,
                mode=iv.InterviewMode.VIDEO,
                outcome=iv.InterviewOutcome.PENDING,
                round_label=None,
                location=None,
                notes=None,
                created_at=AT,
                updated_at=datetime(2026, 1, 1),  # noqa: DTZ001
            )

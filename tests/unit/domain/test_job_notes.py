"""Job-note domain tests: draft validation and entity shape."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from job_tracker_api.domain.job_notes import (
    JOB_NOTE_BODY_MAX_LENGTH,
    JobNote,
    JobNoteDraft,
)
from job_tracker_api.domain.validation import DomainValidationError, JobId, JobNoteId

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _draft(body: str = "Ask about on-call") -> JobNoteDraft:
    return JobNoteDraft(job_id=JobId(3), body=body)


class TestJobNoteDraft:
    def test_strips_and_keeps_body(self) -> None:
        draft = _draft("  spaced note  ")
        assert draft.body == "spaced note"
        assert draft.job_id == JobId(3)

    def test_rejects_blank_body(self) -> None:
        with pytest.raises(DomainValidationError, match="body is required"):
            _draft("   ")

    def test_rejects_overlong_body(self) -> None:
        with pytest.raises(DomainValidationError, match="at most"):
            _draft("x" * (JOB_NOTE_BODY_MAX_LENGTH + 1))

    def test_accepts_body_at_max_length(self) -> None:
        draft = _draft("x" * JOB_NOTE_BODY_MAX_LENGTH)
        assert len(draft.body) == JOB_NOTE_BODY_MAX_LENGTH


class TestJobNote:
    def test_entity_carries_id_job_body_and_timestamp(self) -> None:
        note = JobNote(id=JobNoteId(9), job_id=JobId(3), body="note", created_at=NOW)
        assert note.id == JobNoteId(9)
        assert note.job_id == JobId(3)
        assert note.body == "note"
        assert note.created_at == NOW

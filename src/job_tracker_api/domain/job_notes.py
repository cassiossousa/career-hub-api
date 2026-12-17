"""Job-note domain types: user annotations on catalog job postings.

Notes are job-scoped (unlike application notes, which live on the tracking
application): they capture triage reasoning before a job is applied to.
See ``.agents/context/`` job-annotations work.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from job_tracker_api.domain.validation import (
    JobId,
    JobNoteId,
    clean_text,
)

JOB_NOTE_BODY_MAX_LENGTH = 5000


class JobNoteNotFoundError(LookupError):
    """Raised when a referenced job note does not exist."""


@dataclass(frozen=True, slots=True)
class JobNote:
    """Persisted note attached to a job posting."""

    id: JobNoteId
    job_id: JobId
    body: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class JobNoteDraft:
    """Validated input for creating a job note."""

    job_id: JobId
    body: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "body",
            clean_text(self.body, field="body", max_length=JOB_NOTE_BODY_MAX_LENGTH),
        )


class JobNoteRepository(Protocol):
    """Persistence contract for job notes."""

    def add(self, draft: JobNoteDraft) -> JobNote:
        """Persist a validated draft and return the stored note."""

    def list_by_job(self, job_id: JobId) -> tuple[JobNote, ...]:
        """Return notes for a job, oldest first."""

    def delete(self, note_id: JobNoteId) -> bool:
        """Delete a note; returns False when it does not exist."""

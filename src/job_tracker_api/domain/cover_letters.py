"""Cover letter domain types: one letter per application.

A cover letter is a single-locale plain-text document (subject + body) —
JSON structure and PDF/print rendering are deferred to the client. Upsert
semantics mirror the resume endpoint minus the lock-on-submit rule: letters
stay editable for the life of the application. See
``.agents/context/0020-cover-letters.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from job_tracker_api.domain.validation import (
    ApplicationId,
    CoverLetterId,
    clean_locale,
    clean_optional_text,
    clean_text,
)

COVER_LETTER_SUBJECT_MAX_LENGTH = 300
COVER_LETTER_BODY_MAX_LENGTH = 50_000


class CoverLetterNotFoundError(LookupError):
    """Raised when an application has no cover letter."""


@dataclass(frozen=True, slots=True)
class CoverLetterDraft:
    """Validated input for creating/updating a cover letter."""

    application_id: ApplicationId
    locale: str
    body_text: str
    subject: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "locale", clean_locale(self.locale))
        object.__setattr__(
            self,
            "subject",
            clean_optional_text(
                self.subject, field="subject", max_length=COVER_LETTER_SUBJECT_MAX_LENGTH
            ),
        )
        object.__setattr__(
            self,
            "body_text",
            clean_text(self.body_text, field="body_text", max_length=COVER_LETTER_BODY_MAX_LENGTH),
        )


@dataclass(frozen=True, slots=True)
class CoverLetter:
    """Persisted cover letter."""

    id: CoverLetterId
    application_id: ApplicationId
    locale: str
    subject: str | None
    body_text: str
    created_at: datetime
    updated_at: datetime


class CoverLetterRepository(Protocol):
    """Persistence contract for cover letters (one per application)."""

    def get_by_application(self, application_id: ApplicationId) -> CoverLetter | None:
        """Return the application's cover letter, or None."""
        ...

    def upsert(self, draft: CoverLetterDraft) -> CoverLetter:
        """Insert or replace the application's cover letter."""
        ...

    def delete(self, application_id: ApplicationId) -> bool:
        """Delete the application's cover letter; False when absent."""
        ...

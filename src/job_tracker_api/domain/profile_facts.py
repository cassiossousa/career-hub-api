"""Profile facts domain types: canonical key→value answers for employer forms.

Facts are the single source of truth for the recurring questions job
applications ask (work authorization, sponsorship, salary, relocation,
links, demographics). Auto-apply form fillers and the review UI resolve
answers from here before falling back to per-application documents. See
``.agents/context/0027-profile-facts.md``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from job_tracker_api.domain.validation import (
    TEXT_MAX_LENGTH,
    DomainValidationError,
    clean_text,
)

FACT_KEY_MAX_LENGTH = 64
FACT_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class FactCategory(StrEnum):
    """Grouping for profile facts, mirroring common application form sections."""

    IDENTITY = "identity"
    CONTACT = "contact"
    WORK_AUTHORIZATION = "work_authorization"
    COMPENSATION = "compensation"
    LOGISTICS = "logistics"
    LINKS = "links"
    DEMOGRAPHICS = "demographics"
    PREFERENCES = "preferences"


class FactSensitivity(StrEnum):
    """PII facts are never sent to third parties without explicit review."""

    NORMAL = "normal"
    PII = "pii"


class ProfileFactNotFoundError(LookupError):
    """Raised when a referenced profile fact does not exist."""


def clean_fact_key(value: str, *, field: str = "key") -> str:
    """Validate a fact key: lowercase slug, letters/digits/underscores."""
    cleaned = clean_text(value, field=field, max_length=FACT_KEY_MAX_LENGTH).lower()
    if not FACT_KEY_PATTERN.match(cleaned):
        raise DomainValidationError(
            f"{field} must match {FACT_KEY_PATTERN.pattern} (lowercase slug)"
        )
    return cleaned


@dataclass(frozen=True, slots=True)
class ProfileFact:
    """Persisted profile fact identified by its canonical key."""

    id: int
    key: str
    category: FactCategory
    value: str
    sensitivity: FactSensitivity
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "key", clean_fact_key(self.key))
        if not isinstance(self.category, FactCategory):
            object.__setattr__(self, "category", FactCategory(self.category))
        if not isinstance(self.sensitivity, FactSensitivity):
            object.__setattr__(self, "sensitivity", FactSensitivity(self.sensitivity))
        object.__setattr__(
            self, "value", clean_text(self.value, field="value", max_length=TEXT_MAX_LENGTH)
        )


@dataclass(frozen=True, slots=True)
class ProfileFactDraft:
    """Validated input for creating or replacing a profile fact."""

    key: str
    category: FactCategory
    value: str
    sensitivity: FactSensitivity = FactSensitivity.NORMAL

    def __post_init__(self) -> None:
        object.__setattr__(self, "key", clean_fact_key(self.key))
        if not isinstance(self.category, FactCategory):
            object.__setattr__(self, "category", FactCategory(self.category))
        if not isinstance(self.sensitivity, FactSensitivity):
            object.__setattr__(self, "sensitivity", FactSensitivity(self.sensitivity))
        object.__setattr__(
            self, "value", clean_text(self.value, field="value", max_length=TEXT_MAX_LENGTH)
        )


class ProfileFactRepository(Protocol):
    """Persistence contract for the profile-facts store."""

    def list_all(
        self,
        *,
        category: FactCategory | None,
        limit: int,
        offset: int,
    ) -> tuple[list[ProfileFact], int]:
        """Return facts ordered by key, optionally filtered by category."""
        ...

    def get_by_key(self, key: str) -> ProfileFact | None:
        """Return a single fact by key, or None."""
        ...

    def upsert(self, draft: ProfileFactDraft) -> ProfileFact:
        """Insert or replace the fact for ``draft.key``."""
        ...

    def delete_by_key(self, key: str) -> bool:
        """Delete a fact; return False when it does not exist."""
        ...

"""Recruiter-interaction domain types: log of conversations and interviews
that already happened.

Unlike ``interviews`` (scheduled rounds bound to an application), an
interaction is a standalone record: it may reference a contact and/or an
application, but neither is required — many recruiter chats precede any job
record. ``occurred_on`` is the authoritative "when" (a bare date); the
optional ``occurred_at`` adds a precise instant for calendar consumers.
See ``.agents/context/0045-recruiter-interactions.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Protocol

from job_tracker_api.domain.job_types import (
    _require_aware_datetime,
    _validate_currency,
    _validate_salary,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    ContactId,
    DomainValidationError,
    InteractionId,
    ResumeId,
    clean_optional_text,
    clean_tags,
    clean_text,
)

INTERACTION_COMPANY_MAX_LENGTH = 200
INTERACTION_ROLE_MAX_LENGTH = 200
INTERACTION_RESUME_REF_MAX_LENGTH = 500
INTERACTION_NOTES_MAX_LENGTH = 2000
INTERACTION_TRANSCRIPT_MAX_LENGTH = 40_000
INTERACTION_Q_MAX_LENGTH = 200


class InteractionKind(StrEnum):
    """What kind of contact this record represents."""

    CONVERSATION = "conversation"
    INTERVIEW = "interview"
    OUTREACH = "outreach"
    OTHER = "other"


class InteractionChannel(StrEnum):
    """How the interaction took place."""

    PHONE = "phone"
    VIDEO = "video"
    IN_PERSON = "in_person"
    EMAIL = "email"
    LINKEDIN = "linkedin"
    OTHER = "other"


class InteractionOutcome(StrEnum):
    """How the interaction landed, as recorded by the user."""

    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"
    NEXT_STEPS = "next_steps"


class ResumeKind(StrEnum):
    """Which resume artifact the recruiter saw."""

    PORTFOLIO = "portfolio"
    TAILORED = "tailored"
    CUSTOM_PDF = "custom_pdf"
    LINKEDIN = "linkedin"
    OTHER = "other"


class InteractionSort(StrEnum):
    """List ordering over ``occurred_on``/``occurred_at``."""

    OCCURRED_DESC = "occurred_desc"
    OCCURRED_ASC = "occurred_asc"


class InteractionNotFoundError(LookupError):
    """Raised when a referenced interaction does not exist."""


def _clean_short(value: str | None, *, field: str, max_length: int) -> str | None:
    return clean_optional_text(value, field=field, max_length=max_length)


def _clean_currency_opt(value: str | None) -> str | None:
    if value is None:
        return None
    return _validate_currency(value)


def validate_salary_expectation(
    salary_min: int | None, salary_max: int | None, salary_currency: str | None
) -> None:
    """Salary bounds require a currency; bounds themselves reuse job rules."""
    _validate_salary(salary_min, salary_max)
    if (salary_min is not None or salary_max is not None) and not salary_currency:
        raise DomainValidationError("salary_currency is required when salary bounds are set")


def _validate_salary_fields(draft: InteractionDraft | InteractionPatch) -> None:
    validate_salary_expectation(draft.salary_min, draft.salary_max, draft.salary_currency)


def _coerce_opt_enum[EnumT: StrEnum](value: EnumT | str | None, enum: type[EnumT]) -> EnumT | None:
    if value is None or isinstance(value, enum):
        return value
    return enum(value)


def _clean_interaction_text_fields(
    *,
    company: str | None,
    role: str | None,
    resume_ref: str | None,
    notes: str | None,
    transcript: str | None,
) -> tuple[str | None, str | None, str | None, str | None, str | None]:
    return (
        _clean_short(company, field="company", max_length=INTERACTION_COMPANY_MAX_LENGTH),
        _clean_short(role, field="role", max_length=INTERACTION_ROLE_MAX_LENGTH),
        _clean_short(resume_ref, field="resume_ref", max_length=INTERACTION_RESUME_REF_MAX_LENGTH),
        clean_optional_text(notes, field="notes", max_length=INTERACTION_NOTES_MAX_LENGTH),
        clean_optional_text(
            transcript, field="transcript", max_length=INTERACTION_TRANSCRIPT_MAX_LENGTH
        ),
    )


@dataclass(frozen=True, slots=True)
class InteractionDraft:
    """Validated input for logging a recruiter interaction."""

    occurred_on: date
    kind: InteractionKind = InteractionKind.CONVERSATION
    occurred_at: datetime | None = None
    channel: InteractionChannel | None = None
    outcome: InteractionOutcome | None = None
    contact_id: ContactId | None = None
    application_id: ApplicationId | None = None
    company: str | None = None
    role: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    resume_kind: ResumeKind | None = None
    resume_ref: str | None = None
    resume_id: ResumeId | None = None
    notes: str | None = None
    transcript: str | None = None
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_aware_datetime(self.occurred_at, field="occurred_at")
        object.__setattr__(
            self,
            "kind",
            _coerce_opt_enum(self.kind, InteractionKind) or InteractionKind.CONVERSATION,
        )
        object.__setattr__(self, "channel", _coerce_opt_enum(self.channel, InteractionChannel))
        object.__setattr__(self, "outcome", _coerce_opt_enum(self.outcome, InteractionOutcome))
        object.__setattr__(self, "resume_kind", _coerce_opt_enum(self.resume_kind, ResumeKind))
        object.__setattr__(self, "salary_currency", _clean_currency_opt(self.salary_currency))
        _validate_salary_fields(self)
        (
            company,
            role,
            resume_ref,
            notes,
            transcript,
        ) = _clean_interaction_text_fields(
            company=self.company,
            role=self.role,
            resume_ref=self.resume_ref,
            notes=self.notes,
            transcript=self.transcript,
        )
        object.__setattr__(self, "company", company)
        object.__setattr__(self, "role", role)
        object.__setattr__(self, "resume_ref", resume_ref)
        object.__setattr__(self, "notes", notes)
        object.__setattr__(self, "transcript", transcript)
        object.__setattr__(self, "tags", clean_tags(self.tags))


@dataclass(frozen=True, slots=True)
class InteractionPatch:
    """Partial update; ``None`` means unchanged, ``clear_*`` clears nullables."""

    occurred_on: date | None = None
    occurred_at: datetime | None = None
    clear_occurred_at: bool = False
    kind: InteractionKind | None = None
    channel: InteractionChannel | None = None
    clear_channel: bool = False
    outcome: InteractionOutcome | None = None
    clear_outcome: bool = False
    contact_id: ContactId | None = None
    clear_contact_id: bool = False
    application_id: ApplicationId | None = None
    clear_application_id: bool = False
    company: str | None = None
    clear_company: bool = False
    role: str | None = None
    clear_role: bool = False
    salary_min: int | None = None
    clear_salary_min: bool = False
    salary_max: int | None = None
    clear_salary_max: bool = False
    salary_currency: str | None = None
    clear_salary_currency: bool = False
    resume_kind: ResumeKind | None = None
    clear_resume_kind: bool = False
    resume_ref: str | None = None
    clear_resume_ref: bool = False
    resume_id: ResumeId | None = None
    clear_resume_id: bool = False
    notes: str | None = None
    clear_notes: bool = False
    transcript: str | None = None
    clear_transcript: bool = False
    tags: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        _check_patch_invariants(self)
        if self.occurred_at is not None:
            _require_aware_datetime(self.occurred_at, field="occurred_at")
        object.__setattr__(self, "kind", _coerce_opt_enum(self.kind, InteractionKind))
        object.__setattr__(self, "channel", _coerce_opt_enum(self.channel, InteractionChannel))
        object.__setattr__(self, "outcome", _coerce_opt_enum(self.outcome, InteractionOutcome))
        object.__setattr__(self, "resume_kind", _coerce_opt_enum(self.resume_kind, ResumeKind))
        if self.salary_currency is not None:
            object.__setattr__(self, "salary_currency", _clean_currency_opt(self.salary_currency))
        _validate_patch_salary(self)
        self._clean_text_fields()
        if self.tags is not None:
            object.__setattr__(self, "tags", clean_tags(self.tags))

    def _clean_text_fields(self) -> None:
        (
            company,
            role,
            resume_ref,
            notes,
            transcript,
        ) = _clean_interaction_text_fields(
            company=self.company,
            role=self.role,
            resume_ref=self.resume_ref,
            notes=self.notes,
            transcript=self.transcript,
        )
        object.__setattr__(self, "company", company)
        object.__setattr__(self, "role", role)
        object.__setattr__(self, "resume_ref", resume_ref)
        object.__setattr__(self, "notes", notes)
        object.__setattr__(self, "transcript", transcript)


def _validate_patch_salary(patch: InteractionPatch) -> None:
    """Partial salary updates stay internally consistent.

    Merged-state validation (patch + stored row) happens in the service;
    here we only reject a patch that is self-contradictory — setting a bound
    while simultaneously clearing the currency, or bounds that violate the
    shared salary rules on their own.
    """
    sets_bound = patch.salary_min is not None or patch.salary_max is not None
    if sets_bound and patch.clear_salary_currency:
        raise DomainValidationError("clear_salary_currency cannot be combined with salary bounds")
    _validate_salary(patch.salary_min, patch.salary_max)


def _check_patch_invariants(patch: InteractionPatch) -> None:
    for flag, value, field in (
        (patch.clear_occurred_at, patch.occurred_at, "occurred_at"),
        (patch.clear_channel, patch.channel, "channel"),
        (patch.clear_outcome, patch.outcome, "outcome"),
        (patch.clear_contact_id, patch.contact_id, "contact_id"),
        (patch.clear_application_id, patch.application_id, "application_id"),
        (patch.clear_company, patch.company, "company"),
        (patch.clear_role, patch.role, "role"),
        (patch.clear_salary_min, patch.salary_min, "salary_min"),
        (patch.clear_salary_max, patch.salary_max, "salary_max"),
        (patch.clear_salary_currency, patch.salary_currency, "salary_currency"),
        (patch.clear_resume_kind, patch.resume_kind, "resume_kind"),
        (patch.clear_resume_ref, patch.resume_ref, "resume_ref"),
        (patch.clear_resume_id, patch.resume_id, "resume_id"),
        (patch.clear_notes, patch.notes, "notes"),
        (patch.clear_transcript, patch.transcript, "transcript"),
    ):
        if flag and value is not None:
            raise DomainValidationError(f"clear_{field} cannot be combined with {field}")


@dataclass(frozen=True, slots=True)
class Interaction:
    """Persisted recruiter interaction."""

    id: InteractionId
    occurred_on: date
    kind: InteractionKind
    occurred_at: datetime | None
    channel: InteractionChannel | None
    outcome: InteractionOutcome | None
    contact_id: ContactId | None
    application_id: ApplicationId | None
    company: str | None
    role: str | None
    salary_min: int | None
    salary_max: int | None
    salary_currency: str | None
    resume_kind: ResumeKind | None
    resume_ref: str | None
    resume_id: ResumeId | None
    notes: str | None
    transcript: str | None
    tags: tuple[str, ...]
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        _require_aware_datetime(self.occurred_at, field="occurred_at")
        _require_aware_datetime(self.created_at, field="created_at")
        _require_aware_datetime(self.updated_at, field="updated_at")
        validate_salary_expectation(self.salary_min, self.salary_max, self.salary_currency)
        object.__setattr__(
            self,
            "kind",
            _coerce_opt_enum(self.kind, InteractionKind) or InteractionKind.CONVERSATION,
        )
        object.__setattr__(self, "channel", _coerce_opt_enum(self.channel, InteractionChannel))
        object.__setattr__(self, "outcome", _coerce_opt_enum(self.outcome, InteractionOutcome))
        object.__setattr__(self, "resume_kind", _coerce_opt_enum(self.resume_kind, ResumeKind))
        object.__setattr__(self, "tags", clean_tags(self.tags))


@dataclass(frozen=True, slots=True)
class InteractionQuery:
    """Bounded list query for interactions."""

    kind: InteractionKind | None = None
    channel: InteractionChannel | None = None
    outcome: InteractionOutcome | None = None
    contact_id: ContactId | None = None
    application_id: ApplicationId | None = None
    occurred_from: date | None = None
    occurred_to: date | None = None
    q: str | None = None
    sort: InteractionSort = InteractionSort.OCCURRED_DESC
    limit: int = 50
    offset: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", _coerce_opt_enum(self.kind, InteractionKind))
        object.__setattr__(self, "channel", _coerce_opt_enum(self.channel, InteractionChannel))
        object.__setattr__(self, "outcome", _coerce_opt_enum(self.outcome, InteractionOutcome))
        object.__setattr__(
            self,
            "sort",
            _coerce_opt_enum(self.sort, InteractionSort) or InteractionSort.OCCURRED_DESC,
        )
        if self.q is not None:
            cleaned = clean_text(self.q, field="q", max_length=INTERACTION_Q_MAX_LENGTH)
            object.__setattr__(self, "q", cleaned)
        if (
            self.occurred_from is not None
            and self.occurred_to is not None
            and self.occurred_from > self.occurred_to
        ):
            raise DomainValidationError("occurred_from must not be after occurred_to")


class InteractionRepository(Protocol):
    """Persistence contract used by the interaction service."""

    def list_filtered(self, query: InteractionQuery) -> tuple[list[Interaction], int]:
        """Return filtered interactions with the total count."""
        ...

    def get(self, interaction_id: InteractionId) -> Interaction | None:
        """Return a single interaction by id, or None."""
        ...

    def add(self, draft: InteractionDraft) -> Interaction:
        """Persist a validated draft and return the stored interaction."""
        ...

    def update(self, interaction_id: InteractionId, patch: InteractionPatch) -> Interaction | None:
        """Apply a partial update and return the updated interaction, or None."""
        ...

    def delete(self, interaction_id: InteractionId) -> bool:
        """Delete an interaction; return False when it does not exist."""
        ...

    def list_in_range(self, start: datetime, end: datetime, *, limit: int) -> list[Interaction]:
        """Return interactions overlapping ``[start, end)`` for the calendar feed.

        Timed rows match on ``occurred_at``; date-only rows (``occurred_at``
        NULL) match when ``occurred_on`` falls inside the range's UTC dates.
        """
        ...

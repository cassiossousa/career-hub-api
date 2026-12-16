"""Partial-update contract for recruiter touchpoints.

``None`` means unchanged; ``clear_*`` flags null out nullable columns.
Merged-state validation against the stored row happens in the service —
this module only rejects self-contradictory patches.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from job_tracker_api.domain.job_types import _require_aware_datetime, _validate_salary
from job_tracker_api.domain.touchpoints import (
    ResumeKind,
    TouchpointChannel,
    TouchpointKind,
    TouchpointOutcome,
    _clean_currency_opt,
    _coerce_opt_enum,
    _set_cleaned_text_fields,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    ContactId,
    DomainValidationError,
    ResumeId,
    clean_tags,
)


@dataclass(frozen=True, slots=True)
class TouchpointPatch:
    """Partial update; ``None`` means unchanged, ``clear_*`` clears nullables."""

    occurred_on: date | None = None
    occurred_at: datetime | None = None
    clear_occurred_at: bool = False
    kind: TouchpointKind | None = None
    channel: TouchpointChannel | None = None
    clear_channel: bool = False
    outcome: TouchpointOutcome | None = None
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
        object.__setattr__(self, "kind", _coerce_opt_enum(self.kind, TouchpointKind))
        object.__setattr__(self, "channel", _coerce_opt_enum(self.channel, TouchpointChannel))
        object.__setattr__(self, "outcome", _coerce_opt_enum(self.outcome, TouchpointOutcome))
        object.__setattr__(self, "resume_kind", _coerce_opt_enum(self.resume_kind, ResumeKind))
        if self.salary_currency is not None:
            object.__setattr__(self, "salary_currency", _clean_currency_opt(self.salary_currency))
        _validate_patch_salary(self)
        _set_cleaned_text_fields(self)
        if self.tags is not None:
            object.__setattr__(self, "tags", clean_tags(self.tags))


def _validate_patch_salary(patch: TouchpointPatch) -> None:
    """Reject patches that are self-contradictory on their own.

    Merged-state validation (patch + stored row) happens in the service;
    here we only reject a patch that sets a bound while simultaneously
    clearing the currency, or bounds that violate the shared salary rules.
    """
    sets_bound = patch.salary_min is not None or patch.salary_max is not None
    if sets_bound and patch.clear_salary_currency:
        raise DomainValidationError("clear_salary_currency cannot be combined with salary bounds")
    _validate_salary(patch.salary_min, patch.salary_max)


def _check_patch_invariants(patch: TouchpointPatch) -> None:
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

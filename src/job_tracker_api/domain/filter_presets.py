"""Saved filter presets: named, scoped blobs of list-filter parameters.

Presets store *parameters*, not query semantics — the FE applies them to the
existing ``GET /api/jobs`` / ``GET /api/applications`` filters client-side.
Payload keys are whitelisted per scope and values restricted to JSON
scalars (strings, ints, bools, lists of strings, null) so a preset can
never smuggle arbitrary JSON into a filter. See
``.agents/context/0022-filter-presets.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from job_tracker_api.domain.validation import (
    DomainValidationError,
    DuplicateJobError,
    FilterPresetId,
    clean_text,
)

PRESET_NAME_MAX_LENGTH = 100
MAX_PRESET_PAYLOAD_KEYS = 20
PRESET_PAYLOAD_MAX_STRING = 500

# Query-param names each scope's list endpoint actually accepts. Anything
# else is rejected so presets stay honest filter blobs.
JOBS_PAYLOAD_KEYS = frozenset(
    {
        "source",
        "level",
        "area",
        "location",
        "remoteOnly",
        "maxAgeDays",
        "sort",
        "tag",
        "preset",
    }
)
APPLICATIONS_PAYLOAD_KEYS = frozenset({"status", "jobId", "tag", "followUp"})


class FilterPresetScope(StrEnum):
    """Which list endpoint a preset applies to."""

    JOBS = "jobs"
    APPLICATIONS = "applications"


_PAYLOAD_KEYS: dict[FilterPresetScope, frozenset[str]] = {
    FilterPresetScope.JOBS: JOBS_PAYLOAD_KEYS,
    FilterPresetScope.APPLICATIONS: APPLICATIONS_PAYLOAD_KEYS,
}


class FilterPresetNotFoundError(LookupError):
    """Raised when a referenced filter preset does not exist."""


class FilterPresetConflictError(DuplicateJobError):
    """Raised when a preset name is already taken."""


def _clean_payload(scope: FilterPresetScope, payload: dict[str, object]) -> dict[str, object]:
    if len(payload) > MAX_PRESET_PAYLOAD_KEYS:
        raise DomainValidationError(f"payload must have at most {MAX_PRESET_PAYLOAD_KEYS} keys")
    allowed = _PAYLOAD_KEYS[scope]
    cleaned: dict[str, object] = {}
    for key, value in payload.items():
        if key not in allowed:
            raise DomainValidationError(f"payload key {key!r} is not valid for scope {scope.value}")
        cleaned[key] = _clean_payload_value(value, field=key)
    return cleaned


def _clean_string_value(value: str, *, field: str) -> str:
    if len(value) > PRESET_PAYLOAD_MAX_STRING:
        raise DomainValidationError(
            f"payload[{field}] must be at most {PRESET_PAYLOAD_MAX_STRING} characters"
        )
    return value


def _clean_list_value(value: list[object], *, field: str) -> list[str]:
    if not all(isinstance(item, str) for item in value):
        raise DomainValidationError(f"payload[{field}] lists must contain only strings")
    if len(value) > MAX_PRESET_PAYLOAD_KEYS:
        raise DomainValidationError(f"payload[{field}] list is too long")
    return [
        clean_text(str(item), field=field, max_length=PRESET_PAYLOAD_MAX_STRING) for item in value
    ]


def _clean_payload_value(value: object, *, field: str) -> object:
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, str):
        return _clean_string_value(value, field=field)
    if isinstance(value, list):
        return _clean_list_value(value, field=field)
    raise DomainValidationError(
        f"payload[{field}] must be a string, number, boolean, or string list"
    )


@dataclass(frozen=True, slots=True)
class FilterPresetDraft:
    """Validated input for creating a filter preset."""

    name: str
    scope: FilterPresetScope
    payload: dict[str, object]

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "name", clean_text(self.name, field="name", max_length=PRESET_NAME_MAX_LENGTH)
        )
        if not isinstance(self.scope, FilterPresetScope):
            object.__setattr__(self, "scope", FilterPresetScope(self.scope))
        object.__setattr__(self, "payload", _clean_payload(self.scope, self.payload))


@dataclass(frozen=True, slots=True)
class FilterPresetPatch:
    """Partial update; ``None`` means unchanged."""

    name: str | None = None
    scope: FilterPresetScope | None = None
    payload: dict[str, object] | None = None

    def __post_init__(self) -> None:
        if self.name is not None:
            object.__setattr__(
                self,
                "name",
                clean_text(self.name, field="name", max_length=PRESET_NAME_MAX_LENGTH),
            )
        object.__setattr__(self, "scope", _as_scope(self.scope))
        if self.payload is not None and self.scope is not None:
            object.__setattr__(self, "payload", _clean_payload(self.scope, self.payload))


def _as_scope(value: FilterPresetScope | str | None) -> FilterPresetScope | None:
    if value is None or isinstance(value, FilterPresetScope):
        return value
    return FilterPresetScope(str(value))


@dataclass(frozen=True, slots=True)
class FilterPreset:
    """Persisted filter preset."""

    id: FilterPresetId
    name: str
    scope: FilterPresetScope
    payload: dict[str, object]
    created_at: datetime
    updated_at: datetime


class FilterPresetRepository(Protocol):
    """Persistence contract for filter presets."""

    def list_all(self, *, limit: int, offset: int) -> tuple[list[FilterPreset], int]:
        """Return presets ordered by name, with total count."""
        ...

    def get(self, preset_id: FilterPresetId) -> FilterPreset | None:
        """Return a single preset by id, or None."""
        ...

    def add(self, draft: FilterPresetDraft) -> FilterPreset:
        """Persist a validated draft; raises FilterPresetConflictError on dup name."""
        ...

    def update(self, preset_id: FilterPresetId, patch: FilterPresetPatch) -> FilterPreset | None:
        """Apply a partial update; returns updated preset or None."""
        ...

    def delete(self, preset_id: FilterPresetId) -> bool:
        """Delete a preset; return False when it does not exist."""
        ...

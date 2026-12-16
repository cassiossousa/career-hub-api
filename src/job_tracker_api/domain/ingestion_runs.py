"""Ingestion run records: status enum, draft/entity, repository protocol.

Split from ``ingestion.py`` to keep the fetcher/item module under the
length cap; re-exported there so ``domain.ingestion`` import paths stay
stable. See ``.agents/context/0024-ingestion-pipeline.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.domain.validation import (
    DomainValidationError,
    IngestionRunId,
    clean_optional_text,
)

MAX_INGESTION_ERROR_LENGTH = 500


class IngestionRunStatus(StrEnum):
    """Terminal states of a synchronous ingestion run."""

    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"


class IngestionRunNotFoundError(LookupError):
    """Raised when a referenced ingestion run does not exist."""


@dataclass(frozen=True, slots=True)
class IngestionRunDraft:
    """Validated input for recording an ingestion run."""

    source: JobSource
    status: IngestionRunStatus
    fetched: int
    inserted: int
    updated: int
    failed: int
    error: str | None
    started_at: datetime
    finished_at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.source, JobSource):
            object.__setattr__(self, "source", JobSource(self.source))
        if not isinstance(self.status, IngestionRunStatus):
            object.__setattr__(self, "status", IngestionRunStatus(self.status))
        counts = (self.fetched, self.inserted, self.updated, self.failed)
        if any(value < 0 for value in counts):
            raise DomainValidationError("run counts must be non-negative")
        object.__setattr__(
            self,
            "error",
            clean_optional_text(self.error, field="error", max_length=MAX_INGESTION_ERROR_LENGTH),
        )
        for value, field_name in (
            (self.started_at, "started_at"),
            (self.finished_at, "finished_at"),
        ):
            if value.tzinfo is None:
                raise DomainValidationError(f"{field_name} must be timezone-aware")


@dataclass(frozen=True, slots=True)
class IngestionRun:
    """Persisted ingestion run record."""

    id: IngestionRunId
    source: JobSource
    status: IngestionRunStatus
    fetched: int
    inserted: int
    updated: int
    failed: int
    error: str | None
    started_at: datetime
    finished_at: datetime
    created_at: datetime


class IngestionRunRepository(Protocol):
    """Persistence contract for ingestion runs."""

    def add(self, draft: IngestionRunDraft) -> IngestionRun:
        """Persist a completed run record."""
        ...

    def get(self, run_id: IngestionRunId) -> IngestionRun | None:
        """Return a single run by id, or None."""
        ...

    def list_all(self, *, limit: int, offset: int) -> tuple[list[IngestionRun], int]:
        """Return runs newest-first with total count."""
        ...

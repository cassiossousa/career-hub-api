"""Ingestion run request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import ApiModel, str_enum
from job_tracker_api.domain.ingestion import IngestionRunStatus
from job_tracker_api.domain.job_types import JobSource

_SOURCE_FIELD = Annotated[JobSource, BeforeValidator(str_enum(JobSource))]
_SOURCE_OPTIONAL_FIELD = Annotated[JobSource | None, BeforeValidator(str_enum(JobSource))]


class IngestionRunCreate(ApiModel):
    """Trigger runs; omitted ``source`` means "all ingestible sources"."""

    source: _SOURCE_OPTIONAL_FIELD = None


class IngestionRunResponse(ApiModel):
    id: int
    started_at: datetime
    finished_at: datetime
    created_at: datetime
    source: JobSource
    status: IngestionRunStatus
    fetched: int
    error: str | None
    inserted: int
    updated: int
    failed: int


class IngestionRunListResponse(ApiModel):
    runs: list[IngestionRunResponse]
    total: int


class FilterReevaluationRequest(ApiModel):
    """Recompute ``filter_result``; omitted ``source`` means all jobs."""

    source: _SOURCE_OPTIONAL_FIELD = None


class FilterReevaluationResponse(ApiModel):
    evaluated: int = Field(ge=0)
    truncated: bool

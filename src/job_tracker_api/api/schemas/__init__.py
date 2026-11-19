"""API schemas package: re-exports keep ``api.schemas`` import paths stable."""

from __future__ import annotations

from job_tracker_api.api.schemas.applications import (
    ApplicationCreate,
    ApplicationListResponse,
    ApplicationPatch,
    ApplicationResponse,
)
from job_tracker_api.api.schemas.common import (
    ApiModel,
    ErrorBody,
    ErrorDetail,
    ErrorResponse,
    HealthResponse,
    JsonInt,
    error_response_docs,
)
from job_tracker_api.api.schemas.jobs import (
    JobCreate,
    JobListResponse,
    JobPatch,
    JobResponse,
    JobStatsResponse,
    RequirementSchema,
)
from job_tracker_api.api.schemas.matching import (
    MatchRequest,
    MatchResponse,
)
from job_tracker_api.api.schemas.portfolio import (
    PortfolioDocument,
    PortfolioResponse,
)
from job_tracker_api.api.schemas.resumes import (
    ResumeCreate,
    ResumeDocument,
    ResumeListResponse,
    ResumeResponse,
)

__all__ = [
    "ApiModel",
    "ApplicationCreate",
    "ApplicationListResponse",
    "ApplicationPatch",
    "ApplicationResponse",
    "ErrorBody",
    "ErrorDetail",
    "ErrorResponse",
    "HealthResponse",
    "JobCreate",
    "JobListResponse",
    "JobPatch",
    "JobResponse",
    "JobStatsResponse",
    "JsonInt",
    "MatchRequest",
    "MatchResponse",
    "PortfolioDocument",
    "PortfolioResponse",
    "RequirementSchema",
    "ResumeCreate",
    "ResumeDocument",
    "ResumeListResponse",
    "ResumeResponse",
    "error_response_docs",
]

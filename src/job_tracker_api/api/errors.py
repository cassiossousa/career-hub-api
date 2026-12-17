"""Consistent error envelope and exception handlers."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from job_tracker_api.api.http_methods import response_headers
from job_tracker_api.api.schemas import ErrorBody, ErrorDetail, ErrorResponse
from job_tracker_api.domain.applications import ApplicationNotFoundError
from job_tracker_api.domain.apply_runs import (
    ApplyRunConflictError,
    ApplyRunNotFoundError,
    InvalidApplyRunTransitionError,
)
from job_tracker_api.domain.contacts import ContactNotFoundError
from job_tracker_api.domain.cover_letters import CoverLetterNotFoundError
from job_tracker_api.domain.filter_presets import FilterPresetNotFoundError
from job_tracker_api.domain.github_projects import (
    GithubProjectsNotConfiguredError,
    GithubProjectsUnavailableError,
)
from job_tracker_api.domain.ingestion import IngestionRunNotFoundError
from job_tracker_api.domain.interviews import InterviewNotFoundError
from job_tracker_api.domain.job_notes import JobNoteNotFoundError
from job_tracker_api.domain.offers import OfferNotFoundError
from job_tracker_api.domain.profile_facts import ProfileFactNotFoundError
from job_tracker_api.domain.resumes import ResumeLockedError, ResumeNotFoundError
from job_tracker_api.domain.skill_groups import SkillGroupInUseError, SkillGroupNotFoundError
from job_tracker_api.domain.skills import SkillNotFoundError
from job_tracker_api.domain.touchpoints import TouchpointNotFoundError
from job_tracker_api.domain.validation import (
    DomainValidationError,
    DuplicateJobError,
    JobNotFoundError,
    PortfolioNotFoundError,
)

logger = logging.getLogger(__name__)

_STATUS_CODES = {
    status.HTTP_400_BAD_REQUEST: "bad_request",
    status.HTTP_401_UNAUTHORIZED: "unauthorized",
    status.HTTP_403_FORBIDDEN: "forbidden",
    status.HTTP_404_NOT_FOUND: "not_found",
    status.HTTP_405_METHOD_NOT_ALLOWED: "method_not_allowed",
    status.HTTP_413_CONTENT_TOO_LARGE: "payload_too_large",
    status.HTTP_409_CONFLICT: "conflict",
    status.HTTP_422_UNPROCESSABLE_CONTENT: "validation_error",
}


@dataclass(frozen=True, slots=True)
class ErrorSpec:
    """One error-envelope response to emit."""

    status_code: int
    code: str
    message: str
    details: list[ErrorDetail] | None = None
    headers: Mapping[str, str] | None = None


def _error_response(spec: ErrorSpec) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(code=spec.code, message=spec.message, details=spec.details)
    )
    return JSONResponse(
        status_code=spec.status_code,
        content=body.model_dump(mode="json", by_alias=True, exclude_none=True),
        headers=spec.headers,
    )


async def http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):
        raise exc
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed"
    return _error_response(
        ErrorSpec(
            exc.status_code,
            _STATUS_CODES.get(exc.status_code, "http_error"),
            detail,
            headers=response_headers(request, exc),
        )
    )


async def request_validation_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        raise exc
    errors = exc.errors()
    if any(error.get("type") == "json_invalid" for error in errors):
        return _error_response(
            ErrorSpec(status.HTTP_400_BAD_REQUEST, "bad_request", "Malformed JSON body")
        )

    details = [
        ErrorDetail(
            location=[str(part) for part in error.get("loc", ())],
            message=str(error.get("msg", "Invalid value")),
            type=str(error.get("type", "value_error")),
        )
        for error in errors
    ]
    return _error_response(
        ErrorSpec(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "validation_error",
            "Request validation failed",
            details=details,
        )
    )


async def domain_validation_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, DomainValidationError):
        raise exc
    return _error_response(
        ErrorSpec(status.HTTP_422_UNPROCESSABLE_CONTENT, "validation_error", str(exc))
    )


_NOT_FOUND_ERRORS = frozenset(
    (
        JobNotFoundError,
        PortfolioNotFoundError,
        ApplicationNotFoundError,
        InterviewNotFoundError,
        ContactNotFoundError,
        CoverLetterNotFoundError,
        FilterPresetNotFoundError,
        IngestionRunNotFoundError,
        JobNoteNotFoundError,
        TouchpointNotFoundError,
        OfferNotFoundError,
        ProfileFactNotFoundError,
        ResumeNotFoundError,
        SkillGroupNotFoundError,
        SkillNotFoundError,
        ApplyRunNotFoundError,
    )
)


async def not_found_handler(request: Request, exc: Exception) -> JSONResponse:
    if not any(isinstance(exc, not_found) for not_found in _NOT_FOUND_ERRORS):
        raise exc
    return _error_response(ErrorSpec(status.HTTP_404_NOT_FOUND, "not_found", str(exc)))


async def conflict_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(
        exc,
        (
            DuplicateJobError,
            ApplyRunConflictError,
            InvalidApplyRunTransitionError,
            SkillGroupInUseError,
        ),
    ):
        raise exc
    return _error_response(ErrorSpec(status.HTTP_409_CONFLICT, "conflict", str(exc)))


async def resume_locked_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ResumeLockedError):
        raise exc
    return _error_response(ErrorSpec(status.HTTP_409_CONFLICT, "resume_locked", str(exc)))


async def upstream_unavailable_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, GithubProjectsUnavailableError):
        raise exc
    return _error_response(
        ErrorSpec(
            status.HTTP_502_BAD_GATEWAY,
            "upstream_unavailable",
            "Upstream service unavailable",
        )
    )


async def github_projects_not_configured_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, GithubProjectsNotConfiguredError):
        raise exc
    return _error_response(
        ErrorSpec(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "service_unavailable",
            "GitHub projects feed is not configured",
        )
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled exception", exc_info=exc)
    return _error_response(
        ErrorSpec(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "internal_error",
            "Internal server error",
        )
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, request_validation_handler)
    app.add_exception_handler(DomainValidationError, domain_validation_handler)
    for not_found_exc in _NOT_FOUND_ERRORS:
        app.add_exception_handler(not_found_exc, not_found_handler)
    app.add_exception_handler(DuplicateJobError, conflict_handler)
    app.add_exception_handler(SkillGroupInUseError, conflict_handler)
    app.add_exception_handler(ApplyRunConflictError, conflict_handler)
    app.add_exception_handler(InvalidApplyRunTransitionError, conflict_handler)
    app.add_exception_handler(ResumeLockedError, resume_locked_handler)
    app.add_exception_handler(GithubProjectsUnavailableError, upstream_unavailable_handler)
    app.add_exception_handler(
        GithubProjectsNotConfiguredError, github_projects_not_configured_handler
    )
    app.add_exception_handler(Exception, unhandled_exception_handler)

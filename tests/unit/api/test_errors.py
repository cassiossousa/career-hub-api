"""Unit tests for API error handlers' guard clauses and envelopes."""

from __future__ import annotations

import asyncio

import pytest
from fastapi import Request
from starlette.exceptions import HTTPException as StarletteHTTPException

from job_tracker_api.api import errors
from job_tracker_api.domain.github_projects import GithubProjectsNotConfiguredError
from job_tracker_api.domain.interactions import InteractionNotFoundError
from job_tracker_api.domain.validation import DomainValidationError


def _request() -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "headers": []})


def test_http_exception_handler_rejects_foreign_exc() -> None:
    with pytest.raises(ValueError, match="nope"):
        asyncio.run(errors.http_exception_handler(_request(), ValueError("nope")))


def test_http_exception_handler_non_string_detail() -> None:
    exc = StarletteHTTPException(status_code=418)
    response = asyncio.run(errors.http_exception_handler(_request(), exc))
    assert response.status_code == 418
    assert b'"http_error"' in response.body


def test_request_validation_handler_rejects_foreign_exc() -> None:
    with pytest.raises(RuntimeError, match="nope"):
        asyncio.run(errors.request_validation_handler(_request(), RuntimeError("nope")))


def test_domain_validation_handler_maps_to_422() -> None:
    response = asyncio.run(
        errors.domain_validation_handler(_request(), DomainValidationError("name is required"))
    )
    assert response.status_code == 422
    assert b'"validation_error"' in response.body


def test_domain_validation_handler_rejects_foreign_exc() -> None:
    with pytest.raises(KeyError):
        asyncio.run(errors.domain_validation_handler(_request(), KeyError("nope")))


def test_github_projects_not_configured_handler_maps_to_503() -> None:
    response = asyncio.run(
        errors.github_projects_not_configured_handler(
            _request(), GithubProjectsNotConfiguredError("GITHUB_USERNAME is not configured")
        )
    )
    assert response.status_code == 503
    assert b'"service_unavailable"' in response.body


def test_github_projects_not_configured_handler_rejects_foreign_exc() -> None:
    with pytest.raises(ValueError, match="nope"):
        asyncio.run(errors.github_projects_not_configured_handler(_request(), ValueError("nope")))


def test_not_found_handler_maps_interaction_to_404() -> None:
    response = asyncio.run(
        errors.not_found_handler(_request(), InteractionNotFoundError("interaction 7 not found"))
    )
    assert response.status_code == 404
    assert b'"not_found"' in response.body


def test_not_found_handler_rejects_foreign_exc() -> None:
    with pytest.raises(ValueError, match="nope"):
        asyncio.run(errors.not_found_handler(_request(), ValueError("nope")))


def test_unhandled_exception_handler_returns_500() -> None:
    response = asyncio.run(errors.unhandled_exception_handler(_request(), RuntimeError("boom")))
    assert response.status_code == 500
    assert b'"internal_error"' in response.body


def test_http_exception_handler_405_includes_computed_allow() -> None:
    from types import SimpleNamespace

    route = SimpleNamespace(path="/api/jobs", methods={"GET", "POST"})
    scope = {
        "type": "http",
        "method": "DELETE",
        "path": "/api/jobs",
        "headers": [],
        "app": SimpleNamespace(routes=[route]),
    }
    request = Request(scope)
    exc = StarletteHTTPException(status_code=405)
    response = asyncio.run(errors.http_exception_handler(request, exc))
    assert response.status_code == 405
    assert response.headers["allow"] == "GET, POST"

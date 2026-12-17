"""Unit tests for API error handlers' guard clauses and envelopes."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import cast

import pytest
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from job_tracker_api.api import errors
from job_tracker_api.domain.github_projects import (
    GithubProjectsNotConfiguredError,
    GithubProjectsUnavailableError,
)
from job_tracker_api.domain.job_notes import JobNoteNotFoundError
from job_tracker_api.domain.touchpoints import TouchpointNotFoundError
from job_tracker_api.domain.validation import DomainValidationError, JobNotFoundError


def _request() -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "headers": []})


def _body(response: JSONResponse) -> dict[str, object]:
    parsed: object = json.loads(bytes(response.body))
    assert isinstance(parsed, dict)
    return parsed


def _error(response: JSONResponse) -> dict[str, object]:
    error = _body(response)["error"]
    assert isinstance(error, dict)
    return error


def test_http_exception_handler_rejects_foreign_exc() -> None:
    with pytest.raises(ValueError, match="nope"):
        asyncio.run(errors.http_exception_handler(_request(), ValueError("nope")))


def test_http_exception_handler_non_string_detail() -> None:
    exc = StarletteHTTPException(status_code=418, detail=cast(str, 123))
    response = asyncio.run(errors.http_exception_handler(_request(), exc))
    assert response.status_code == 418
    assert _error(response) == {
        "code": "http_error",
        "message": "Request failed",
    }


def test_http_exception_handler_default_detail_phrase() -> None:
    exc = StarletteHTTPException(status_code=404)
    response = asyncio.run(errors.http_exception_handler(_request(), exc))
    assert _error(response) == {"code": "not_found", "message": "Not Found"}


def test_http_exception_handler_string_detail_and_mapped_code() -> None:
    exc = StarletteHTTPException(status_code=404, detail="job 3 not found")
    response = asyncio.run(errors.http_exception_handler(_request(), exc))
    assert response.status_code == 404
    assert _error(response) == {"code": "not_found", "message": "job 3 not found"}


def test_http_exception_handler_400_maps_to_bad_request() -> None:
    exc = StarletteHTTPException(status_code=400, detail="bad input")
    response = asyncio.run(errors.http_exception_handler(_request(), exc))
    assert _error(response)["code"] == "bad_request"


def test_http_exception_handler_422_maps_to_validation_error() -> None:
    exc = StarletteHTTPException(status_code=422, detail="invalid")
    response = asyncio.run(errors.http_exception_handler(_request(), exc))
    assert _error(response)["code"] == "validation_error"


def test_request_validation_handler_rejects_foreign_exc() -> None:
    with pytest.raises(RuntimeError, match="nope"):
        asyncio.run(errors.request_validation_handler(_request(), RuntimeError("nope")))


def test_domain_validation_handler_maps_to_422() -> None:
    response = asyncio.run(
        errors.domain_validation_handler(_request(), DomainValidationError("name is required"))
    )
    assert response.status_code == 422
    assert _error(response) == {"code": "validation_error", "message": "name is required"}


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
    assert _error(response) == {
        "code": "service_unavailable",
        "message": "GitHub projects feed is not configured",
    }


def test_github_projects_not_configured_handler_rejects_foreign_exc() -> None:
    with pytest.raises(ValueError, match="nope"):
        asyncio.run(errors.github_projects_not_configured_handler(_request(), ValueError("nope")))


def test_upstream_unavailable_handler_maps_to_502() -> None:
    response = asyncio.run(
        errors.upstream_unavailable_handler(_request(), GithubProjectsUnavailableError("down"))
    )
    assert response.status_code == 502
    assert _error(response) == {
        "code": "upstream_unavailable",
        "message": "Upstream service unavailable",
    }


def test_upstream_unavailable_handler_rejects_foreign_exc() -> None:
    with pytest.raises(RuntimeError, match="nope"):
        asyncio.run(errors.upstream_unavailable_handler(_request(), RuntimeError("nope")))


def test_not_found_handler_maps_touchpoint_to_404() -> None:
    response = asyncio.run(
        errors.not_found_handler(_request(), TouchpointNotFoundError("touchpoint 7 not found"))
    )
    assert response.status_code == 404
    assert _error(response) == {"code": "not_found", "message": "touchpoint 7 not found"}


def test_not_found_handler_rejects_foreign_exc() -> None:
    with pytest.raises(ValueError, match="nope"):
        asyncio.run(errors.not_found_handler(_request(), ValueError("nope")))


def test_unhandled_exception_handler_returns_500() -> None:
    response = asyncio.run(errors.unhandled_exception_handler(_request(), RuntimeError("boom")))
    assert response.status_code == 500
    assert _error(response) == {
        "code": "internal_error",
        "message": "Internal server error",
    }


def test_unhandled_exception_handler_logs_with_exc_info(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(
        errors.logger,
        "error",
        lambda msg, **kwargs: calls.append((msg, kwargs)),
    )
    exc = RuntimeError("boom")
    asyncio.run(errors.unhandled_exception_handler(_request(), exc))
    assert calls == [("Unhandled exception", {"exc_info": exc})]


def test_http_exception_handler_405_includes_computed_allow() -> None:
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


def test_not_found_handler_maps_job_note_not_found() -> None:
    response = asyncio.run(
        errors.not_found_handler(_request(), JobNoteNotFoundError("job note 4 not found"))
    )
    assert response.status_code == 404
    assert _error(response) == {"code": "not_found", "message": "job note 4 not found"}


def test_not_found_handler_maps_every_registered_domain_error() -> None:
    for exc_type in vars(errors)["_NOT_FOUND_ERRORS"]:
        response = asyncio.run(errors.not_found_handler(_request(), exc_type("missing")))
        assert response.status_code == 404
        assert _error(response)["code"] == "not_found"


def test_request_validation_handler_maps_malformed_json_to_400() -> None:
    request = Request({"type": "http", "method": "POST", "path": "/api/jobs", "headers": []})
    exc = RequestValidationError(
        [{"type": "json_invalid", "loc": ("body",), "msg": "JSON decode error", "input": "{"}]
    )
    response = asyncio.run(errors.request_validation_handler(request, exc))
    assert response.status_code == 400
    assert _error(response) == {
        "code": "bad_request",
        "message": "Malformed JSON body",
    }


def test_request_validation_handler_malformed_json_wins_over_field_errors() -> None:
    request = Request({"type": "http", "method": "POST", "path": "/api/jobs", "headers": []})
    exc = RequestValidationError(
        [
            {"type": "missing", "loc": ("body", "title"), "msg": "Field required", "input": {}},
            {"type": "json_invalid", "loc": ("body",), "msg": "JSON decode error", "input": "{"},
        ]
    )
    response = asyncio.run(errors.request_validation_handler(request, exc))
    assert response.status_code == 400
    assert _error(response)["code"] == "bad_request"


def test_request_validation_handler_maps_field_errors_to_422() -> None:
    request = Request({"type": "http", "method": "POST", "path": "/api/jobs", "headers": []})
    exc = RequestValidationError(
        [{"type": "missing", "loc": ("body", "title"), "msg": "Field required", "input": {}}]
    )
    response = asyncio.run(errors.request_validation_handler(request, exc))
    assert response.status_code == 422
    assert _error(response) == {
        "code": "validation_error",
        "message": "Request validation failed",
        "details": [
            {"location": ["body", "title"], "message": "Field required", "type": "missing"}
        ],
    }


def test_request_validation_handler_applies_entry_defaults() -> None:
    request = Request({"type": "http", "method": "POST", "path": "/api/jobs", "headers": []})
    exc = RequestValidationError([{"input": {}}])
    response = asyncio.run(errors.request_validation_handler(request, exc))
    assert _error(response)["details"] == [
        {"location": [], "message": "Invalid value", "type": "value_error"}
    ]


def test_request_validation_handler_stringifies_loc_parts_and_message() -> None:
    request = Request({"type": "http", "method": "POST", "path": "/api/jobs", "headers": []})
    exc = RequestValidationError(
        [{"type": "list_type", "loc": ("body", "items", 0), "msg": 17, "input": {}}]
    )
    response = asyncio.run(errors.request_validation_handler(request, exc))
    details = _error(response)["details"]
    assert details == [{"location": ["body", "items", "0"], "message": "17", "type": "list_type"}]


def test_request_validation_handler_preserves_multiple_details_in_order() -> None:
    request = Request({"type": "http", "method": "POST", "path": "/api/jobs", "headers": []})
    exc = RequestValidationError(
        [
            {"type": "missing", "loc": ("body", "a"), "msg": "first", "input": {}},
            {"type": "missing", "loc": ("body", "b"), "msg": "second", "input": {}},
        ]
    )
    response = asyncio.run(errors.request_validation_handler(request, exc))
    details = _error(response)["details"]
    assert isinstance(details, list)
    assert [d["message"] for d in details] == ["first", "second"]
    assert [d["location"] for d in details] == [["body", "a"], ["body", "b"]]


def test_conflict_handler_rejects_foreign_exc() -> None:
    with pytest.raises(RuntimeError, match="nope"):
        asyncio.run(errors.conflict_handler(_request(), RuntimeError("nope")))


def test_conflict_handler_maps_duplicate_job() -> None:
    from job_tracker_api.domain.validation import DuplicateJobError

    response = asyncio.run(
        errors.conflict_handler(_request(), DuplicateJobError("job already exists"))
    )
    assert response.status_code == 409
    assert _error(response) == {"code": "conflict", "message": "job already exists"}


def test_resume_locked_handler_maps_to_409() -> None:
    from job_tracker_api.domain.resumes import ResumeLockedError

    response = asyncio.run(
        errors.resume_locked_handler(_request(), ResumeLockedError("resume is locked"))
    )
    assert response.status_code == 409
    assert _error(response) == {"code": "resume_locked", "message": "resume is locked"}


def test_resume_locked_handler_rejects_foreign_exc() -> None:
    with pytest.raises(RuntimeError, match="nope"):
        asyncio.run(errors.resume_locked_handler(_request(), RuntimeError("nope")))


def test_register_exception_handlers_registers_all_domains() -> None:
    app = FastAPI()
    errors.register_exception_handlers(app)
    registered = set(app.exception_handlers)
    for exc_type in vars(errors)["_NOT_FOUND_ERRORS"]:
        assert exc_type in registered
    assert StarletteHTTPException in registered
    assert RequestValidationError in registered
    assert DomainValidationError in registered
    assert Exception in registered


def test_not_found_handler_uses_job_not_found_error() -> None:
    response = asyncio.run(errors.not_found_handler(_request(), JobNotFoundError("job 9 gone")))
    assert _error(response) == {"code": "not_found", "message": "job 9 gone"}

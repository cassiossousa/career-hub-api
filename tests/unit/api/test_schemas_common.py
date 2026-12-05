"""Unit tests for api.schemas.common OpenAPI helpers."""

from __future__ import annotations

from job_tracker_api.api.schemas.common import error_response_docs


def test_error_response_docs_covers_503() -> None:
    docs = error_response_docs(503)
    assert docs[503]["description"] == "Service unavailable"

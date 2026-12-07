"""Unit tests for api.schemas.common OpenAPI helpers."""

from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from job_tracker_api.api.schemas.common import TagSlug, error_response_docs

_TAG = TypeAdapter(TagSlug)


def test_error_response_docs_covers_503() -> None:
    docs = error_response_docs(503)
    assert docs[503]["description"] == "Service unavailable"


def test_tag_slug_accepts_slug_shapes() -> None:
    for value in ("python", "Full-Stack", "a1-b2", "x" * 40):
        assert _TAG.validate_python(value) == value


@pytest.mark.parametrize(
    "value",
    ["", " ", "has space", "under_score", "-lead", "trail-", "a--b", "x" * 41],
)
def test_tag_slug_rejects_non_slug_shapes(value: str) -> None:
    with pytest.raises(ValidationError):
        _TAG.validate_python(value)

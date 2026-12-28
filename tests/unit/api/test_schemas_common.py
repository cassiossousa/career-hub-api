"""Unit tests for api.schemas.common OpenAPI helpers."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import TypeAdapter, ValidationError

from job_tracker_api.api.schemas.common import (
    ErrorResponse,
    TagSlug,
    error_response_docs,
    iso_date,
    iso_datetime,
)

_TAG = TypeAdapter(TagSlug)


def test_error_response_docs_covers_503() -> None:
    docs = error_response_docs(503)
    assert docs[503]["description"] == "Service unavailable"
    assert docs[503]["model"] is ErrorResponse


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


def test_iso_datetime_accepts_in_range_values() -> None:
    assert iso_datetime("2026-03-01T12:00:00Z") == datetime(2026, 3, 1, 12, 0, tzinfo=UTC)
    assert iso_datetime(None) is None
    sentinel = datetime.fromisoformat("2026-01-01T00:00:00")
    assert iso_datetime(sentinel) is sentinel


@pytest.mark.parametrize(
    "value",
    [
        "0001-01-01T00:00:00+06:00",  # UTC underflows to year 0
        "9999-12-31T23:00:00-06:00",  # UTC overflows to year 10000
    ],
)
def test_iso_datetime_rejects_out_of_utc_range(value: str) -> None:
    with pytest.raises(ValueError, match=r"^datetime is out of the representable UTC range$"):
        iso_datetime(value)


def test_iso_date_passes_none_through() -> None:
    assert iso_date(None) is None

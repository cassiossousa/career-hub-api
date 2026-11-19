"""Tests for API request/response schemas."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from job_tracker_api.api.schemas import ErrorResponse, HealthResponse


def test_health_response_serializes_timestamp_as_utc_z() -> None:
    response = HealthResponse(status="ok", timestamp=datetime(2024, 1, 2, 3, 4, 5, tzinfo=UTC))
    dumped = response.model_dump(mode="json", by_alias=True)
    assert dumped["status"] == "ok"
    assert dumped["timestamp"] == "2024-01-02T03:04:05Z"


def test_health_response_treats_naive_datetime_as_utc() -> None:
    naive = datetime(2024, 1, 1, tzinfo=UTC).replace(tzinfo=None)
    response = HealthResponse(status="ok", timestamp=naive)
    dumped = response.model_dump(mode="json", by_alias=True)
    assert dumped["timestamp"] == "2024-01-01T00:00:00Z"


def test_health_response_converts_offset_to_utc() -> None:
    offset = timezone(timedelta(hours=2))
    response = HealthResponse(status="ok", timestamp=datetime(2024, 1, 1, 12, 0, 0, tzinfo=offset))
    dumped = response.model_dump(mode="json", by_alias=True)
    assert dumped["timestamp"] == "2024-01-01T10:00:00Z"


def test_error_response_envelope_shape() -> None:
    response = ErrorResponse.model_validate(
        {"error": {"code": "not_found", "message": "Missing", "details": None}}
    )
    dumped = response.model_dump(mode="json", by_alias=True, exclude_none=True)
    assert dumped == {"error": {"code": "not_found", "message": "Missing"}}

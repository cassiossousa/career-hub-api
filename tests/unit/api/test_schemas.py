"""Tests for API request/response schemas."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from job_tracker_api.api.schemas import ErrorResponse, HealthResponse
from job_tracker_api.api.schemas.apply_runs import (
    to_apply_fill_plan_response,
    to_apply_run_response,
)
from job_tracker_api.domain.apply_fill import ApplyFillPlan
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    ApplyProvider,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import ApplyRun, ApplyRunStatus
from job_tracker_api.domain.validation import ApplicationId, ApplyRunId, JobId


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


def test_to_apply_run_response_maps_entity() -> None:
    now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    field = ApplyFormField(
        key="email",
        label="Email",
        kind=ApplyFormFieldKind.TEXT,
        required=True,
    )
    answer = ProposedAnswer(value="a@b.c", source=ApplyAnswerSource.FACT, confidence=0.9)
    run = ApplyRun(
        id=ApplyRunId(7),
        application_id=ApplicationId(3),
        job_id=JobId(9),
        status=ApplyRunStatus.QUEUED,
        provider=ApplyProvider.SOLIDES,
        created_at=now,
        updated_at=now,
        form_fields=(field,),
        proposed_answers={"email": answer},
        artifacts={"resume.txt": "..."},
    )
    response = to_apply_run_response(run)
    assert response.id == 7
    assert response.application_id == 3
    assert response.form_fields[0].key == "email"
    assert response.proposed_answers["email"].value == "a@b.c"
    assert response.artifacts == {"resume.txt": "..."}


def test_to_apply_fill_plan_response_nests_run() -> None:
    now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    run = ApplyRun(
        id=ApplyRunId(7),
        application_id=ApplicationId(3),
        job_id=JobId(9),
        status=ApplyRunStatus.QUEUED,
        provider=ApplyProvider.SOLIDES,
        created_at=now,
        updated_at=now,
    )
    plan = ApplyFillPlan(run=run, apply_url="https://x/curriculo", slots={"email": "a@b.c"})
    response = to_apply_fill_plan_response(plan)
    assert response.apply_url == "https://x/curriculo"
    assert response.slots == {"email": "a@b.c"}
    assert response.run.id == 7

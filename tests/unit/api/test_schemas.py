"""Tests for API request/response schemas."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from job_tracker_api.api.schemas import ErrorResponse, HealthResponse
from job_tracker_api.api.schemas.apply_runs import (
    ApplyFillFieldReport,
    ApplyFillReport,
    fill_report_from_wire,
    to_apply_fill_plan_response,
    to_apply_run_response,
)
from job_tracker_api.domain.apply_fill import ApplyFillPlan, FillFieldReport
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


def _full_apply_run() -> ApplyRun:
    now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    field = ApplyFormField(
        key="email",
        label="Email",
        kind=ApplyFormFieldKind.TEXT,
        required=True,
    )
    answer = ProposedAnswer(value="a@b.c", source=ApplyAnswerSource.FACT, confidence=0.9)
    return ApplyRun(
        id=ApplyRunId(7),
        application_id=ApplicationId(3),
        job_id=JobId(9),
        status=ApplyRunStatus.FILLED,
        provider=ApplyProvider.SOLIDES,
        attempt=2,
        created_at=now,
        updated_at=now,
        submitted_at=now + timedelta(hours=1),
        form_fields=(field,),
        proposed_answers={"email": answer},
        result={"submitted": True},
        artifacts={"resume.txt": "..."},
        error="boom",
    )


def test_to_apply_run_response_maps_scalar_and_time_fields() -> None:
    run = _full_apply_run()
    response = to_apply_run_response(run)
    assert response.id == 7
    assert response.application_id == 3
    assert response.job_id == 9
    assert response.status is ApplyRunStatus.FILLED
    assert response.provider is ApplyProvider.SOLIDES
    assert response.attempt == 2
    assert response.created_at == run.created_at
    assert response.updated_at == run.updated_at
    assert response.submitted_at == run.submitted_at
    assert response.result == {"submitted": True}
    assert response.artifacts == {"resume.txt": "..."}
    assert response.error == "boom"


def test_to_apply_run_response_maps_nested_collections() -> None:
    run = _full_apply_run()
    response = to_apply_run_response(run)
    field = response.form_fields[0]
    assert field.key == "email"
    assert field.label == "Email"
    assert field.kind is ApplyFormFieldKind.TEXT
    assert field.required is True
    answer = response.proposed_answers["email"]
    assert answer.value == "a@b.c"
    assert answer.source is ApplyAnswerSource.FACT
    assert answer.confidence == 0.9


def test_to_apply_run_response_handles_empty_result_and_no_fields() -> None:
    now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    run = ApplyRun(
        id=ApplyRunId(1),
        application_id=ApplicationId(2),
        job_id=JobId(3),
        status=ApplyRunStatus.QUEUED,
        provider=ApplyProvider.SOLIDES,
        created_at=now,
        updated_at=now,
    )
    response = to_apply_run_response(run)
    assert response.result is None
    assert response.form_fields == []
    assert response.proposed_answers == {}
    assert response.submitted_at is None
    assert response.error is None


def test_to_apply_run_response_field_options_and_section() -> None:
    now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    field = ApplyFormField(
        key="country",
        label="Country",
        kind=ApplyFormFieldKind.SELECT,
        required=False,
        options=("BR", "US"),
        section="Personal",
    )
    run = ApplyRun(
        id=ApplyRunId(1),
        application_id=ApplicationId(2),
        job_id=JobId(3),
        status=ApplyRunStatus.QUEUED,
        provider=ApplyProvider.SOLIDES,
        created_at=now,
        updated_at=now,
        form_fields=(field,),
    )
    response = to_apply_run_response(run)
    mapped = response.form_fields[0]
    assert mapped.options == ["BR", "US"]
    assert mapped.section == "Personal"
    assert mapped.required is False


def test_fill_report_from_wire_maps_all_fields() -> None:
    body = ApplyFillReport(
        filled=[
            ApplyFillFieldReport(key="name", label="Name", reason=None),
            ApplyFillFieldReport(key="email", label="Email", reason="auto"),
        ],
        missed=[ApplyFillFieldReport(key="phone", label="Phone", reason="no fact")],
        done=True,
        blocker=None,
        page_count=3,
        current_url="https://x/curriculo",
    )
    report = fill_report_from_wire(body)
    assert report.filled == (
        FillFieldReport(key="name", label="Name", reason=None),
        FillFieldReport(key="email", label="Email", reason="auto"),
    )
    assert report.missed == (FillFieldReport(key="phone", label="Phone", reason="no fact"),)
    assert report.done is True
    assert report.blocker is None
    assert report.page_count == 3
    assert report.current_url == "https://x/curriculo"


def test_fill_report_from_wire_empty_body_defaults() -> None:
    report = fill_report_from_wire(ApplyFillReport())
    assert report.filled == ()
    assert report.missed == ()
    assert report.done is False
    assert report.blocker is None
    assert report.page_count == 0
    assert report.current_url is None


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

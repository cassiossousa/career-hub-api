"""Apply-run request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import ApiModel, str_enum
from job_tracker_api.domain.apply_fill import ApplyFillPlan, FillFieldReport, FillReport
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    ApplyProvider,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import (
    ApplyReviewAction,
    ApplyRun,
    ApplyRunStatus,
)

ApplyRunStatusField = Annotated[ApplyRunStatus, BeforeValidator(str_enum(ApplyRunStatus))]
ApplyProviderField = Annotated[ApplyProvider, BeforeValidator(str_enum(ApplyProvider))]
ApplyFormFieldKindField = Annotated[
    ApplyFormFieldKind, BeforeValidator(str_enum(ApplyFormFieldKind))
]
ApplyAnswerSourceField = Annotated[ApplyAnswerSource, BeforeValidator(str_enum(ApplyAnswerSource))]
ApplyReviewActionField = Annotated[ApplyReviewAction, BeforeValidator(str_enum(ApplyReviewAction))]


class ApplyFormFieldResponse(ApiModel):
    key: str
    label: str
    kind: ApplyFormFieldKindField
    required: bool
    options: list[str]
    section: str | None


class ProposedAnswerResponse(ApiModel):
    value: str
    source: ApplyAnswerSourceField
    confidence: float


class ApplyRunResponse(ApiModel):
    id: int
    application_id: int
    job_id: int
    status: ApplyRunStatusField
    provider: ApplyProviderField
    attempt: int
    form_fields: list[ApplyFormFieldResponse]
    proposed_answers: dict[str, ProposedAnswerResponse]
    result: dict[str, object] | None
    artifacts: dict[str, object]
    error: str | None
    created_at: datetime
    updated_at: datetime
    submitted_at: datetime | None


class ApplyRunListResponse(ApiModel):
    runs: list[ApplyRunResponse]
    total: int


class ApplyRunReview(ApiModel):
    action: ApplyReviewActionField
    answers: dict[str, str] | None = Field(default=None, max_length=200)


class ApplyRunRedraft(ApiModel):
    field_key: str | None = Field(default=None, max_length=200)


class ApplyArtifactResponse(ApiModel):
    content_type: str
    text: str


class ApplyFillPlanResponse(ApiModel):
    """Fill payload for the browser extension or a copy-paste human.

    ``run`` carries the inspected form fields and proposed answers;
    ``applyUrl`` is the resolved application URL (e.g. the Sólides
    ``/curriculo`` wizard); ``slots`` is the flat canonical-slot value
    map for runtime field matching.
    """

    run: ApplyRunResponse
    apply_url: str
    slots: dict[str, str]


class ApplyFillFieldReport(ApiModel):
    # min_length mirrors the domain's non-blank clean_text requirement.
    key: str = Field(min_length=1, max_length=200)
    label: str = Field(min_length=1, max_length=300)
    reason: str | None = Field(default=None, max_length=300)


class ApplyFillReport(ApiModel):
    """Extension progress update; ``done`` parks the run at ``filled``."""

    filled: list[ApplyFillFieldReport] = Field(default_factory=list, max_length=200)
    missed: list[ApplyFillFieldReport] = Field(default_factory=list, max_length=200)
    done: bool = False
    blocker: str | None = Field(default=None, max_length=500)
    page_count: int = Field(default=0, ge=0, le=100)
    current_url: str | None = Field(default=None, max_length=2000)


def fill_report_from_wire(body: ApplyFillReport) -> FillReport:
    """Narrow the wire model into the domain ``FillReport``."""
    return FillReport(
        filled=tuple(
            FillFieldReport(key=item.key, label=item.label, reason=item.reason)
            for item in body.filled
        ),
        missed=tuple(
            FillFieldReport(key=item.key, label=item.label, reason=item.reason)
            for item in body.missed
        ),
        done=body.done,
        blocker=body.blocker,
        page_count=body.page_count,
        current_url=body.current_url,
    )


def _field_response(field: ApplyFormField) -> ApplyFormFieldResponse:
    return ApplyFormFieldResponse(
        key=field.key,
        label=field.label,
        kind=field.kind,
        required=field.required,
        options=list(field.options),
        section=field.section,
    )


def _answer_response(answer: ProposedAnswer) -> ProposedAnswerResponse:
    return ProposedAnswerResponse(
        value=answer.value, source=answer.source, confidence=answer.confidence
    )


def to_apply_run_response(run: ApplyRun) -> ApplyRunResponse:
    return ApplyRunResponse(
        id=int(run.id),
        application_id=int(run.application_id),
        job_id=int(run.job_id),
        status=run.status,
        provider=run.provider,
        attempt=run.attempt,
        form_fields=[_field_response(field) for field in run.form_fields],
        proposed_answers={
            key: _answer_response(answer) for key, answer in run.proposed_answers.items()
        },
        result=dict(run.result) if run.result is not None else None,
        artifacts=dict(run.artifacts),
        error=run.error,
        created_at=run.created_at,
        updated_at=run.updated_at,
        submitted_at=run.submitted_at,
    )


def to_apply_fill_plan_response(plan: ApplyFillPlan) -> ApplyFillPlanResponse:
    return ApplyFillPlanResponse(
        run=to_apply_run_response(plan.run),
        apply_url=plan.apply_url,
        slots=dict(plan.slots),
    )

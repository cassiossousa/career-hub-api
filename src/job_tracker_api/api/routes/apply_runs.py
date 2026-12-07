"""Apply-run routes: queue, review, and inspect automated applications."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from job_tracker_api.api.dependencies import (
    get_apply_fill_service,
    get_apply_run_service,
    require_api_key,
)
from job_tracker_api.api.query_params import PageParamsDep
from job_tracker_api.api.schemas import (
    ApplyArtifactResponse,
    ApplyFillPlanResponse,
    ApplyFillReport,
    ApplyFormFieldResponse,
    ApplyRunListResponse,
    ApplyRunRedraft,
    ApplyRunResponse,
    ApplyRunReview,
    ProposedAnswerResponse,
    error_response_docs,
    fill_report_from_wire,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.apply_fill import ApplyFillPlan
from job_tracker_api.domain.apply_forms import ApplyFormField, ProposedAnswer
from job_tracker_api.domain.apply_runs import (
    ApplyRun,
    ApplyRunStatus,
)
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    ApplicationId,
    ApplyRunId,
)
from job_tracker_api.services.apply_fill import ApplyFillService
from job_tracker_api.services.apply_runs import ApplyRunService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

ApplyRunServiceDep = Annotated[ApplyRunService, Depends(get_apply_run_service)]
ApplyFillServiceDep = Annotated[ApplyFillService, Depends(get_apply_fill_service)]
RunIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
ApplicationIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
ApplicationIdQuery = Annotated[int | None, Query(ge=1, le=BIGINT_MAX)]


@dataclass(frozen=True, slots=True)
class _ApplyRunFilters:
    status: ApplyRunStatus | None
    application_id: int | None


def _apply_run_filters(
    status_filter: Annotated[ApplyRunStatus | None, Query(alias="status")] = None,
    application_id: ApplicationIdQuery = None,
) -> _ApplyRunFilters:
    return _ApplyRunFilters(status=status_filter, application_id=application_id)


ApplyRunFiltersDep = Annotated[_ApplyRunFilters, Depends(_apply_run_filters)]


# OpenAPI links let contract fuzzers (Schemathesis stateful phase) chain
# created runs into the {run_id} sub-resource operations.
def _apply_run_links(status_code: int, id_expression: str) -> dict[str, object]:
    params = {"run_id": id_expression}
    artifact_params = {"run_id": id_expression, "name": "resume.txt"}
    links = {
        "GetApplyRun": ("get_apply_run_api_apply_runs__run_id__get", params),
        "ReviewApplyRun": ("review_apply_run_api_apply_runs__run_id__patch", params),
        "RedraftApplyRun": ("redraft_apply_run_api_apply_runs__run_id__redraft_post", params),
        "GetApplyFillPlan": (
            "get_apply_fill_plan_api_apply_runs__run_id__fill_plan_get",
            params,
        ),
        "ClaimApplyFill": (
            "claim_apply_fill_api_apply_runs__run_id__fill_claim_post",
            params,
        ),
        "ReportApplyFill": (
            "report_apply_fill_api_apply_runs__run_id__fill_report_post",
            params,
        ),
        "GetApplyArtifact": (
            "get_apply_artifact_api_apply_runs__run_id__artifacts__name__get",
            artifact_params,
        ),
    }
    return {
        "responses": {
            str(status_code): {
                "links": {
                    name: {"operationId": operation_id, "parameters": link_params}
                    for name, (operation_id, link_params) in links.items()
                }
            }
        }
    }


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


def _to_response(run: ApplyRun) -> ApplyRunResponse:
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


@router.post(
    "/api/applications/{application_id}/apply",
    response_model=ApplyRunResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
    openapi_extra=_apply_run_links(201, "$response.body#/id"),
)
def enqueue_apply(
    application_id: ApplicationIdPath, service: ApplyRunServiceDep
) -> ApplyRunResponse:
    return _to_response(service.enqueue(ApplicationId(application_id)))


@router.get(
    "/api/apply-runs",
    response_model=ApplyRunListResponse,
    responses=error_response_docs(401, 422, 500),
    openapi_extra=_apply_run_links(200, "$response.body#/runs/0/id"),
)
def list_apply_runs(
    service: ApplyRunServiceDep,
    page: PageParamsDep,
    filters: ApplyRunFiltersDep,
) -> ApplyRunListResponse:
    runs, total = service.list_runs(
        status=filters.status,
        application_id=(
            ApplicationId(filters.application_id) if filters.application_id is not None else None
        ),
        limit=page.limit,
        offset=page.offset,
    )
    return ApplyRunListResponse(runs=[_to_response(run) for run in runs], total=total)


@router.get(
    "/api/apply-runs/{run_id}",
    response_model=ApplyRunResponse,
    responses=error_response_docs(401, 404, 422, 500),
    openapi_extra=_apply_run_links(200, "$response.body#/id"),
)
def get_apply_run(run_id: RunIdPath, service: ApplyRunServiceDep) -> ApplyRunResponse:
    return _to_response(service.get_run(ApplyRunId(run_id)))


@router.patch(
    "/api/apply-runs/{run_id}",
    response_model=ApplyRunResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
    openapi_extra=_apply_run_links(200, "$response.body#/id"),
)
def review_apply_run(
    run_id: RunIdPath, body: ApplyRunReview, service: ApplyRunServiceDep
) -> ApplyRunResponse:
    return _to_response(
        service.review(ApplyRunId(run_id), action=body.action, answers=body.answers)
    )


@router.post(
    "/api/apply-runs/{run_id}/redraft",
    response_model=ApplyRunResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
    openapi_extra=_apply_run_links(200, "$response.body#/id"),
)
def redraft_apply_run(
    run_id: RunIdPath,
    service: ApplyRunServiceDep,
    body: ApplyRunRedraft | None = None,
) -> ApplyRunResponse:
    field_key = body.field_key if body is not None else None
    return _to_response(service.redraft(ApplyRunId(run_id), field_key=field_key))


def _plan_response(plan: ApplyFillPlan) -> ApplyFillPlanResponse:
    return ApplyFillPlanResponse(
        run=_to_response(plan.run),
        apply_url=plan.apply_url,
        slots=dict(plan.slots),
    )


@router.get(
    "/api/apply-runs/{run_id}/fill-plan",
    response_model=ApplyFillPlanResponse,
    responses=error_response_docs(401, 404, 422, 500),
    openapi_extra=_apply_run_links(200, "$response.body#/run/id"),
)
def get_apply_fill_plan(run_id: RunIdPath, service: ApplyFillServiceDep) -> ApplyFillPlanResponse:
    """Fill payload for the extension or a copy-paste human; any status."""
    return _plan_response(service.fill_plan(ApplyRunId(run_id)))


@router.post(
    "/api/apply-runs/{run_id}/fill-claim",
    response_model=ApplyFillPlanResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
    openapi_extra=_apply_run_links(200, "$response.body#/run/id"),
)
def claim_apply_fill(run_id: RunIdPath, service: ApplyFillServiceDep) -> ApplyFillPlanResponse:
    """Claim an ``awaiting_fill`` run for the extension -> ``filling``."""
    return _plan_response(service.claim(ApplyRunId(run_id)))


@router.post(
    "/api/apply-runs/{run_id}/fill-report",
    response_model=ApplyRunResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
    openapi_extra=_apply_run_links(200, "$response.body#/id"),
)
def report_apply_fill(
    run_id: RunIdPath, body: ApplyFillReport, service: ApplyFillServiceDep
) -> ApplyRunResponse:
    """Extension progress; ``done`` -> ``filled``, ``blocker`` -> ``needs_human``."""
    return _to_response(service.report(ApplyRunId(run_id), fill_report_from_wire(body)))


@router.get(
    "/api/apply-runs/{run_id}/artifacts/{name}",
    response_model=ApplyArtifactResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_apply_artifact(
    run_id: RunIdPath,
    name: Annotated[str, Path(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_.-]+$")],
    service: ApplyRunServiceDep,
) -> ApplyArtifactResponse:
    artifact = service.get_artifact(ApplyRunId(run_id), name)
    return ApplyArtifactResponse(content_type=artifact["contentType"], text=artifact["text"])

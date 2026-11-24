"""Ingestion pipeline routes: trigger runs, list runs, reevaluate filters."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from job_tracker_api.api.dependencies import (
    get_commit_checkpoint,
    get_ingestion_service,
    require_api_key,
)
from job_tracker_api.api.schemas import (
    FilterReevaluationRequest,
    FilterReevaluationResponse,
    IngestionRunCreate,
    IngestionRunListResponse,
    IngestionRunResponse,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.ingestion import IngestionRun
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_OFFSET,
    MAX_PAGE_SIZE,
    IngestionRunId,
)
from job_tracker_api.services.ingestion import IngestionService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

IngestionServiceDep = Annotated[IngestionService, Depends(get_ingestion_service)]
CommitCheckpoint = Annotated[Callable[[IngestionRun], None], Depends(get_commit_checkpoint)]
RunIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]


@router.post(
    "/api/ingestion/runs",
    status_code=status.HTTP_201_CREATED,
    response_model=IngestionRunListResponse,
    responses=error_response_docs(400, 401, 413, 422, 500),
)
def trigger_ingestion_runs(
    body: IngestionRunCreate,
    service: IngestionServiceDep,
    checkpoint: CommitCheckpoint,
) -> IngestionRunListResponse:
    """Run one source (``source``) or all ingestible sources (omitted)."""
    runs = (
        [service.run_source(body.source)]
        if body.source is not None
        else service.run_all(on_run=checkpoint)
    )
    return IngestionRunListResponse(
        runs=[IngestionRunResponse.model_validate(run) for run in runs],
        total=len(runs),
    )


@router.get(
    "/api/ingestion/runs",
    response_model=IngestionRunListResponse,
    responses=error_response_docs(401, 422, 500),
)
def list_ingestion_runs(
    service: IngestionServiceDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> IngestionRunListResponse:
    runs, total = service.list_runs(limit=limit, offset=offset)
    return IngestionRunListResponse(
        runs=[IngestionRunResponse.model_validate(run) for run in runs],
        total=total,
    )


@router.get(
    "/api/ingestion/runs/{run_id:int}",
    response_model=IngestionRunResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_ingestion_run(run_id: RunIdPath, service: IngestionServiceDep) -> IngestionRunResponse:
    return IngestionRunResponse.model_validate(service.get_run(IngestionRunId(run_id)))


@router.post(
    "/api/ingestion/reevaluate",
    response_model=FilterReevaluationResponse,
    responses=error_response_docs(400, 401, 413, 422, 500),
)
def reevaluate_filters(
    body: FilterReevaluationRequest, service: IngestionServiceDep
) -> FilterReevaluationResponse:
    """Recompute ``filter_result`` against current portfolio filters."""
    source: JobSource | None = body.source
    evaluated, truncated = service.reevaluate_filters(source=source)
    return FilterReevaluationResponse(evaluated=evaluated, truncated=truncated)

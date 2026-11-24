"""Saved filter-preset routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status

from job_tracker_api.api.dependencies import get_filter_preset_service, require_api_key
from job_tracker_api.api.schemas import (
    FilterPresetCreate,
    FilterPresetListResponse,
    FilterPresetPatch,
    FilterPresetResponse,
    error_response_docs,
)
from job_tracker_api.api.schemas.filter_presets import PayloadDict
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.filter_presets import (
    FilterPresetDraft,
)
from job_tracker_api.domain.filter_presets import (
    FilterPresetPatch as DomainFilterPresetPatch,
)
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_OFFSET,
    MAX_PAGE_SIZE,
    FilterPresetId,
)
from job_tracker_api.services.filter_presets import FilterPresetService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

FilterPresetServiceDep = Annotated[FilterPresetService, Depends(get_filter_preset_service)]
FilterPresetIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]


def _payload_to_domain(payload: PayloadDict) -> dict[str, object]:
    return {key: value for key, value in payload.items()}


@router.get(
    "/api/filter-presets",
    response_model=FilterPresetListResponse,
    responses=error_response_docs(401, 422, 500),
)
def list_filter_presets(
    service: FilterPresetServiceDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> FilterPresetListResponse:
    presets, total = service.list_presets(limit=limit, offset=offset)
    return FilterPresetListResponse(
        presets=[FilterPresetResponse.model_validate(preset) for preset in presets],
        total=total,
    )


@router.post(
    "/api/filter-presets",
    status_code=status.HTTP_201_CREATED,
    response_model=FilterPresetResponse,
    responses=error_response_docs(400, 401, 409, 413, 422, 500),
)
def create_filter_preset(
    body: FilterPresetCreate, service: FilterPresetServiceDep
) -> FilterPresetResponse:
    draft = FilterPresetDraft(
        name=body.name,
        scope=body.scope,
        payload=_payload_to_domain(body.payload),
    )
    return FilterPresetResponse.model_validate(service.create_preset(draft))


@router.get(
    "/api/filter-presets/{preset_id:int}",
    response_model=FilterPresetResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_filter_preset(
    preset_id: FilterPresetIdPath, service: FilterPresetServiceDep
) -> FilterPresetResponse:
    return FilterPresetResponse.model_validate(service.get_preset(FilterPresetId(preset_id)))


@router.patch(
    "/api/filter-presets/{preset_id:int}",
    response_model=FilterPresetResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
)
def update_filter_preset(
    preset_id: FilterPresetIdPath,
    body: FilterPresetPatch,
    service: FilterPresetServiceDep,
) -> FilterPresetResponse:
    fields = body.model_fields_set
    patch = DomainFilterPresetPatch(
        name=body.name if "name" in fields else None,
        scope=body.scope if "scope" in fields else None,
        payload=(
            _payload_to_domain(body.payload)
            if "payload" in fields and body.payload is not None
            else None
        ),
    )
    return FilterPresetResponse.model_validate(
        service.update_preset(FilterPresetId(preset_id), patch)
    )


@router.delete(
    "/api/filter-presets/{preset_id:int}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_response_docs(401, 404, 422, 500),
)
def delete_filter_preset(
    preset_id: FilterPresetIdPath, service: FilterPresetServiceDep
) -> Response:
    service.delete_preset(FilterPresetId(preset_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)

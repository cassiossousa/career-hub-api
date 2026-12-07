"""Job posting endpoints: list, stats, CRUD."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, status

from job_tracker_api.api.dependencies import get_job_service, require_api_key
from job_tracker_api.api.schemas import (
    DuplicateGroupListResponse,
    DuplicateGroupSchema,
    JobCreate,
    JobListResponse,
    JobPatch,
    JobResponse,
    JobStatsResponse,
    RequirementSchema,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.jobs import (
    MAX_AGE_DAYS,
    JobArea,
    JobDraft,
    JobFilter,
    JobLevel,
    JobSortOrder,
    JobSource,
    Requirement,
)
from job_tracker_api.domain.jobs import (
    JobPatch as DomainJobPatch,
)
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_OFFSET,
    MAX_PAGE_SIZE,
    JobId,
)
from job_tracker_api.services.jobs import MAX_DUPLICATE_SCAN, JobService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

JobServiceDep = Annotated[JobService, Depends(get_job_service)]


def _requirements_from_schema(items: list[RequirementSchema]) -> tuple[Requirement, ...]:
    return tuple(
        Requirement(
            text=item.text,
            classification=item.classification,
            weight=item.weight,
        )
        for item in items
    )


def job_create_to_draft(body: JobCreate) -> JobDraft:
    # model_dump serializes datetimes to "...Z" strings via the field_serializer;
    # pass the parsed objects through so the domain receives real types.
    data = body.model_dump(exclude={"requirements", "posted_at"})
    return JobDraft(
        requirements=_requirements_from_schema(body.requirements),
        posted_at=body.posted_at,
        **data,
    )


def _to_patch(body: JobPatch) -> DomainJobPatch:
    data = body.model_dump(exclude_unset=True, exclude={"requirements", "posted_at"})
    if "requirements" in body.model_fields_set:
        data["requirements"] = _requirements_from_schema(body.requirements or [])
    if "posted_at" in body.model_fields_set:
        data["posted_at"] = body.posted_at
    return DomainJobPatch(**data)


JobIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]


@dataclass(frozen=True, slots=True)
class JobListPage:
    limit: int
    offset: int
    preset: Literal["profile"] | None


@dataclass(frozen=True, slots=True)
class JobListScope:
    source: JobSource | None
    level: JobLevel | None
    area: JobArea | None
    location: str | None


@dataclass(frozen=True, slots=True)
class JobListRefinements:
    remote_only: bool | None
    max_age_days: int | None
    sort: JobSortOrder
    tag: str | None


def _job_list_page(
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
    preset: Literal["profile"] | None = None,
) -> JobListPage:
    return JobListPage(limit=limit, offset=offset, preset=preset)


def _job_list_scope(
    source: JobSource | None = None,
    level: JobLevel | None = None,
    area: JobArea | None = None,
    location: str | None = None,
) -> JobListScope:
    return JobListScope(source=source, level=level, area=area, location=location)


def _job_list_refinements(
    remote_only: Annotated[bool | None, Query(alias="remoteOnly")] = None,
    max_age_days: Annotated[int | None, Query(alias="maxAgeDays", ge=1, le=MAX_AGE_DAYS)] = None,
    sort: JobSortOrder = JobSortOrder.POSTED_DESC,
    tag: str | None = None,
) -> JobListRefinements:
    return JobListRefinements(
        remote_only=remote_only,
        max_age_days=max_age_days,
        sort=sort,
        tag=tag,
    )


JobListPageDep = Annotated[JobListPage, Depends(_job_list_page)]
JobListScopeDep = Annotated[JobListScope, Depends(_job_list_scope)]
JobListRefinementsDep = Annotated[JobListRefinements, Depends(_job_list_refinements)]


@router.get(
    "/api/jobs/stats",
    response_model=JobStatsResponse,
    responses=error_response_docs(401, 500),
)
def job_stats(service: JobServiceDep) -> JobStatsResponse:
    return JobStatsResponse.model_validate(service.stats())


@router.get(
    "/api/jobs/duplicates",
    response_model=DuplicateGroupListResponse,
    responses=error_response_docs(401, 422, 500),
)
def find_job_duplicates(
    service: JobServiceDep,
    limit: Annotated[int, Query(ge=1, le=MAX_DUPLICATE_SCAN)] = MAX_DUPLICATE_SCAN,
) -> DuplicateGroupListResponse:
    groups = service.find_duplicates(limit=limit)
    return DuplicateGroupListResponse(
        groups=tuple(
            DuplicateGroupSchema(canonical_key=group.canonical_key, job_ids=group.job_ids)
            for group in groups
        )
    )


@router.get(
    "/api/jobs",
    response_model=JobListResponse,
    responses=error_response_docs(401, 422, 500),
)
def list_jobs(
    service: JobServiceDep,
    page: JobListPageDep,
    scope: JobListScopeDep,
    refinements: JobListRefinementsDep,
) -> JobListResponse:
    filters = JobFilter(
        source=scope.source,
        level=scope.level,
        area=scope.area,
        location=scope.location,
        remote_only=refinements.remote_only,
        max_age_days=refinements.max_age_days,
        sort=refinements.sort,
        tag=refinements.tag,
    )
    jobs, total = service.list_jobs(
        filters=filters, limit=page.limit, offset=page.offset, preset=page.preset
    )
    return JobListResponse(
        jobs=[JobResponse.model_validate(job) for job in jobs],
        total=total,
    )


# OpenAPI links let contract fuzzers (Schemathesis stateful phase) chain
# created resources into dependent operations instead of guessing IDs.
# ``jobId`` lives in the request body, so the link carries ``requestBody``.
_JOB_CREATE_LINKS = {
    "responses": {
        "201": {
            "links": {
                "CreateApplication": {
                    "operationId": "create_application_api_applications_post",
                    "requestBody": {"jobId": "$response.body#/id"},
                }
            }
        }
    }
}


@router.post(
    "/api/jobs",
    status_code=status.HTTP_201_CREATED,
    response_model=JobResponse,
    responses=error_response_docs(400, 401, 409, 413, 422, 500),
    openapi_extra=_JOB_CREATE_LINKS,
)
def create_job(body: JobCreate, service: JobServiceDep) -> JobResponse:
    return JobResponse.model_validate(service.create_job(job_create_to_draft(body)))


@router.get(
    "/api/jobs/{job_id:int}",
    response_model=JobResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_job(job_id: JobIdPath, service: JobServiceDep) -> JobResponse:
    return JobResponse.model_validate(service.get_job(JobId(job_id)))


@router.patch(
    "/api/jobs/{job_id:int}",
    response_model=JobResponse,
    responses=error_response_docs(400, 401, 404, 413, 422, 500),
)
def update_job(job_id: JobIdPath, body: JobPatch, service: JobServiceDep) -> JobResponse:
    return JobResponse.model_validate(service.update_job(JobId(job_id), _to_patch(body)))

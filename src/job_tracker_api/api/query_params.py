"""Shared query-parameter dependencies for list endpoints.

FastAPI requires every query parameter in a callable signature; grouping
them into ``Depends`` functions keeps handler signatures small while the
parameters still appear (flattened) in the OpenAPI spec.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Query

from job_tracker_api.domain.applications import (
    ApplicationFilter,
    ApplicationFollowUpFilter,
    ApplicationStatus,
)
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_OFFSET,
    MAX_PAGE_SIZE,
    JobId,
)


@dataclass(frozen=True, slots=True)
class PageParams:
    """Bounded ``limit``/``offset`` pagination pair."""

    limit: int
    offset: int


JobIdQuery = Annotated[int | None, Query(alias="jobId", ge=1, le=BIGINT_MAX)]
TagQuery = Annotated[str | None, Query()]
FollowUpQuery = Annotated[ApplicationFollowUpFilter | None, Query(alias="followUp")]


def page_params(
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> PageParams:
    return PageParams(limit=limit, offset=offset)


PageParamsDep = Annotated[PageParams, Depends(page_params)]


def application_filters(
    status_filter: Annotated[ApplicationStatus | None, Query(alias="status")] = None,
    job_id: JobIdQuery = None,
    tag: TagQuery = None,
    follow_up: FollowUpQuery = None,
) -> ApplicationFilter:
    return ApplicationFilter(
        status=status_filter,
        job_id=JobId(job_id) if job_id is not None else None,
        tag=tag,
        follow_up=follow_up,
    )


ApplicationFiltersDep = Annotated[ApplicationFilter, Depends(application_filters)]

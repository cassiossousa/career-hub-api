"""Public GitHub projects feed: featured repos + README-derived fields.

Unauthenticated — it exposes only already-public GitHub data; the token
stays server-side (ADR 0041). ``Cache-Control`` lets CDNs absorb repeat
hits on top of the service's in-memory TTL cache.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from job_tracker_api.api.dependencies import get_github_projects_service
from job_tracker_api.api.schemas import (
    GithubProjectSchema,
    GithubProjectsResponse,
    error_response_docs,
)
from job_tracker_api.api.schemas.portfolio import LocaleSchema
from job_tracker_api.services.github_projects import GithubProjectsService

router = APIRouter()

GithubProjectsServiceDep = Annotated[GithubProjectsService, Depends(get_github_projects_service)]


@router.get(
    "/api/github/projects",
    response_model=GithubProjectsResponse,
    responses=error_response_docs(422, 500, 502, 503),
)
def get_github_projects(
    service: GithubProjectsServiceDep,
    response: Response,
    locale: Annotated[LocaleSchema, Query()] = "en",
) -> GithubProjectsResponse:
    """Featured projects localized for ``locale``.

    Editorial fields resolve from ``README.<locale>.md`` when present,
    falling back per-field to the default README (ADR 0047).
    """
    projects = service.list_projects(locale)
    response.headers["Cache-Control"] = "public, max-age=300"
    return GithubProjectsResponse(
        projects=[GithubProjectSchema.model_validate(project.to_dict()) for project in projects]
    )

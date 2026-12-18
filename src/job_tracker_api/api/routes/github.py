"""Public GitHub projects feed: featured repos + README-derived fields.

Unauthenticated — it exposes only already-public GitHub data; the token
stays server-side (ADR 0041). ``Cache-Control`` lets CDNs absorb repeat
hits on top of the service's in-memory TTL cache.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from job_tracker_api.api.dependencies import (
    get_github_projects_service,
    get_skill_service,
)
from job_tracker_api.api.schemas import (
    GithubProjectSchema,
    GithubProjectsResponse,
    error_response_docs,
)
from job_tracker_api.api.schemas.portfolio import LocaleSchema
from job_tracker_api.domain.skill_text_match import compile_skill_matcher
from job_tracker_api.services.github_projects import (
    GithubProjectsService,
    project_skill_names,
)
from job_tracker_api.services.skills import SkillService

router = APIRouter()

GithubProjectsServiceDep = Annotated[GithubProjectsService, Depends(get_github_projects_service)]
SkillServiceDep = Annotated[SkillService, Depends(get_skill_service)]


@router.get(
    "/api/github/projects",
    response_model=GithubProjectsResponse,
    responses=error_response_docs(422, 500, 502, 503),
)
def get_github_projects(
    service: GithubProjectsServiceDep,
    skills: SkillServiceDep,
    response: Response,
    locale: Annotated[LocaleSchema, Query()] = "en",
) -> GithubProjectsResponse:
    """Featured projects localized for ``locale``.

    Editorial fields resolve from ``README.<locale>.md`` when present,
    falling back per-field to the default README (ADR 0047). ``skills``
    is derived per project from its text against the skill catalog.
    """
    projects = service.list_projects(locale)
    catalog = skills.list_catalog()
    matcher = compile_skill_matcher(catalog)
    response.headers["Cache-Control"] = "public, max-age=300"
    return GithubProjectsResponse(
        projects=[
            GithubProjectSchema.model_validate(
                {**project.to_dict(), "skills": project_skill_names(project, matcher, catalog)}
            )
            for project in projects
        ]
    )

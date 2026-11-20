"""Technical-skill catalog routes + resume skills derivation."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status

from job_tracker_api.api.dependencies import get_skill_service, require_api_key
from job_tracker_api.api.schemas import (
    DerivedSkillGroupResponse,
    DerivedSkillResponse,
    SkillCreate,
    SkillEvidenceResponse,
    SkillListResponse,
    SkillPatch,
    SkillResponse,
    SkillsDerivationResponse,
    error_response_docs,
)
from job_tracker_api.domain.portfolio import SkillCategory
from job_tracker_api.domain.skills import (
    SkillDraft,
)
from job_tracker_api.domain.skills import (
    SkillPatch as DomainSkillPatch,
)
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_OFFSET,
    MAX_PAGE_SIZE,
    ApplicationId,
    SkillId,
)
from job_tracker_api.services.skills import SkillService

router = APIRouter(dependencies=[Depends(require_api_key)])

SkillServiceDep = Annotated[SkillService, Depends(get_skill_service)]
SkillIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
ApplicationIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]


@router.get(
    "/api/skills",
    response_model=SkillListResponse,
    responses=error_response_docs(401, 422, 500),
)
def list_skills(
    service: SkillServiceDep,
    group: Annotated[SkillCategory | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> SkillListResponse:
    skills, total = service.list_skills(group=group, limit=limit, offset=offset)
    return SkillListResponse(
        skills=[SkillResponse.model_validate(skill) for skill in skills],
        total=total,
    )


@router.post(
    "/api/skills",
    status_code=status.HTTP_201_CREATED,
    response_model=SkillResponse,
    responses=error_response_docs(400, 401, 409, 413, 422, 500),
)
def create_skill(body: SkillCreate, service: SkillServiceDep) -> SkillResponse:
    draft = SkillDraft(name=body.name, group=body.group)
    return SkillResponse.model_validate(service.create_skill(draft))


@router.get(
    "/api/skills/{skill_id:int}",
    response_model=SkillResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_skill(skill_id: SkillIdPath, service: SkillServiceDep) -> SkillResponse:
    return SkillResponse.model_validate(service.get_skill(SkillId(skill_id)))


@router.patch(
    "/api/skills/{skill_id:int}",
    response_model=SkillResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
)
def update_skill(
    skill_id: SkillIdPath, body: SkillPatch, service: SkillServiceDep
) -> SkillResponse:
    fields = body.model_fields_set
    patch = DomainSkillPatch(
        name=body.name if "name" in fields else None,
        group=body.group if "group" in fields else None,
    )
    return SkillResponse.model_validate(service.update_skill(SkillId(skill_id), patch))


@router.delete(
    "/api/skills/{skill_id:int}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_response_docs(401, 404, 422, 500),
)
def delete_skill(skill_id: SkillIdPath, service: SkillServiceDep) -> Response:
    service.delete_skill(SkillId(skill_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/api/applications/{application_id:int}/resume/skills",
    response_model=SkillsDerivationResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def derive_resume_skills(
    application_id: ApplicationIdPath, service: SkillServiceDep
) -> SkillsDerivationResponse:
    derivation = service.derive_for_application(ApplicationId(application_id))
    return SkillsDerivationResponse(
        groups=[
            DerivedSkillGroupResponse(
                category=group.category,
                items=[
                    DerivedSkillResponse(
                        name=item.name,
                        evidence=[
                            SkillEvidenceResponse(
                                source=evidence.source,
                                label=evidence.label,
                                text=evidence.text,
                            )
                            for evidence in item.evidence
                        ],
                    )
                    for item in group.items
                ],
            )
            for group in derivation.groups
        ],
        unmatched=list(derivation.unmatched),
    )

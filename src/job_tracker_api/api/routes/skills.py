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
    SkillGroupCreate,
    SkillGroupLabelsListResponse,
    SkillGroupLabelsResponse,
    SkillGroupLabelsUpdate,
    SkillGroupListResponse,
    SkillGroupRename,
    SkillGroupResponse,
    SkillListResponse,
    SkillPatch,
    SkillResponse,
    SkillsDerivationResponse,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.skill_groups import SkillGroupSummary
from job_tracker_api.domain.skills import (
    SkillDraft,
    TechnicalSkill,
)
from job_tracker_api.domain.skills import (
    SkillPatch as DomainSkillPatch,
)
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_OFFSET,
    MAX_PAGE_SIZE,
    SKILL_GROUP_NAME_MAX_LENGTH,
    ApplicationId,
    SkillId,
)
from job_tracker_api.services.skills import SkillService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

SkillServiceDep = Annotated[SkillService, Depends(get_skill_service)]
SkillIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
ApplicationIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
GroupPath = Annotated[str, Path(min_length=1, max_length=SKILL_GROUP_NAME_MAX_LENGTH)]
GroupQuery = Annotated[str | None, Query(min_length=1, max_length=SKILL_GROUP_NAME_MAX_LENGTH)]


def _skill_response(skill: TechnicalSkill) -> SkillResponse:
    return SkillResponse(
        id=int(skill.id),
        name=skill.name,
        group=skill.group,
        labels=dict(skill.labels),
        created_at=skill.created_at,
        updated_at=skill.updated_at,
    )


def _group_response(group: SkillGroupSummary) -> SkillGroupResponse:
    return SkillGroupResponse.model_validate(group)


@router.get(
    "/api/skills",
    response_model=SkillListResponse,
    responses=error_response_docs(401, 422, 500),
)
def list_skills(
    service: SkillServiceDep,
    group: GroupQuery = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> SkillListResponse:
    skills, total = service.list_skills(group=group, limit=limit, offset=offset)
    return SkillListResponse(
        skills=[_skill_response(skill) for skill in skills],
        total=total,
    )


@router.post(
    "/api/skills",
    status_code=status.HTTP_201_CREATED,
    response_model=SkillResponse,
    responses=error_response_docs(400, 401, 409, 413, 422, 500),
)
def create_skill(body: SkillCreate, service: SkillServiceDep) -> SkillResponse:
    draft = SkillDraft(name=body.name, group=body.group, labels=body.labels)
    return _skill_response(service.create_skill(draft))


@router.get(
    "/api/skills/{skill_id:int}",
    response_model=SkillResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_skill(skill_id: SkillIdPath, service: SkillServiceDep) -> SkillResponse:
    return _skill_response(service.get_skill(SkillId(skill_id)))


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
        labels=body.labels if "labels" in fields else None,
    )
    return _skill_response(service.update_skill(SkillId(skill_id), patch))


@router.delete(
    "/api/skills/{skill_id:int}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_response_docs(401, 404, 422, 500),
)
def delete_skill(skill_id: SkillIdPath, service: SkillServiceDep) -> Response:
    service.delete_skill(SkillId(skill_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/api/skill-groups",
    response_model=SkillGroupListResponse,
    responses=error_response_docs(401, 422, 500),
)
def list_skill_groups(service: SkillServiceDep) -> SkillGroupListResponse:
    return SkillGroupListResponse(
        groups=[_group_response(group) for group in service.list_groups()]
    )


@router.post(
    "/api/skill-groups",
    status_code=status.HTTP_201_CREATED,
    response_model=SkillGroupResponse,
    responses=error_response_docs(400, 401, 409, 413, 422, 500),
)
def create_skill_group(body: SkillGroupCreate, service: SkillServiceDep) -> SkillGroupResponse:
    return _group_response(service.create_group(body.name))


@router.patch(
    "/api/skill-groups/{group}",
    response_model=SkillGroupResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
)
def rename_skill_group(
    group: GroupPath, body: SkillGroupRename, service: SkillServiceDep
) -> SkillGroupResponse:
    return _group_response(service.rename_group(group, body.name))


@router.delete(
    "/api/skill-groups/{group}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_response_docs(401, 404, 409, 422, 500),
)
def delete_skill_group(group: GroupPath, service: SkillServiceDep) -> Response:
    service.delete_group(group)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/api/skill-group-labels",
    response_model=SkillGroupLabelsListResponse,
    responses=error_response_docs(401, 422, 500),
)
def list_skill_group_labels(service: SkillServiceDep) -> SkillGroupLabelsListResponse:
    return SkillGroupLabelsListResponse(
        groups=[
            SkillGroupLabelsResponse(group=entry.group, labels=dict(entry.labels))
            for entry in service.list_group_labels()
        ]
    )


@router.put(
    "/api/skill-group-labels/{group}",
    response_model=SkillGroupLabelsResponse,
    responses=error_response_docs(400, 401, 404, 413, 422, 500),
)
def replace_skill_group_labels(
    group: GroupPath,
    body: SkillGroupLabelsUpdate,
    service: SkillServiceDep,
) -> SkillGroupLabelsResponse:
    entry = service.replace_group_labels(group, body.labels)
    return SkillGroupLabelsResponse(group=entry.group, labels=dict(entry.labels))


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

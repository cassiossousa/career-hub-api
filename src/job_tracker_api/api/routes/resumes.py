"""Resume endpoints: standalone resource for per-application documents."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from job_tracker_api.api.dependencies import get_resume_service, require_api_key
from job_tracker_api.api.schemas import (
    ResumeCreate,
    ResumeDocument,
    ResumeListResponse,
    ResumeResponse,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.resumes import Resume, ResumeContent, ResumeDraft
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_OFFSET,
    MAX_PAGE_SIZE,
    ApplicationId,
    ResumeId,
)
from job_tracker_api.services.resumes import ResumeService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

ResumeServiceDep = Annotated[ResumeService, Depends(get_resume_service)]
ResumeIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]


def resume_to_response(resume: Resume) -> ResumeResponse:
    data = resume.content.to_dict()
    data.update(
        {
            "id": int(resume.id),
            "application_id": int(resume.application_id),
            "submitted_at": resume.submitted_at,
            "created_at": resume.created_at,
            "updated_at": resume.updated_at,
        }
    )
    return ResumeResponse.model_validate(data)


def document_to_content(body: ResumeDocument) -> ResumeContent:
    return ResumeContent.from_dict(body.model_dump())


@router.get(
    "/api/resumes",
    response_model=ResumeListResponse,
    responses=error_response_docs(401, 422, 500),
)
def list_resumes(
    service: ResumeServiceDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> ResumeListResponse:
    resumes, total = service.list_resumes(limit=limit, offset=offset)
    return ResumeListResponse(
        resumes=[resume_to_response(resume) for resume in resumes],
        total=total,
    )


@router.post(
    "/api/resumes",
    status_code=status.HTTP_201_CREATED,
    response_model=ResumeResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
)
def create_resume(body: ResumeCreate, service: ResumeServiceDep) -> ResumeResponse:
    draft = ResumeDraft(
        application_id=ApplicationId(body.application_id),
        content=document_to_content(body),
    )
    return resume_to_response(service.create_for_application(draft))


@router.get(
    "/api/resumes/{resume_id:int}",
    response_model=ResumeResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_resume(resume_id: ResumeIdPath, service: ResumeServiceDep) -> ResumeResponse:
    return resume_to_response(service.get_resume(ResumeId(resume_id)))


@router.put(
    "/api/resumes/{resume_id:int}",
    response_model=ResumeResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
)
def update_resume(
    resume_id: ResumeIdPath, body: ResumeDocument, service: ResumeServiceDep
) -> ResumeResponse:
    return resume_to_response(service.update_resume(ResumeId(resume_id), document_to_content(body)))

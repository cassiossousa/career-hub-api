"""Job annotation endpoints: favorite, discard/restore, and notes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response, status

from job_tracker_api.api.dependencies import get_job_service, require_api_key
from job_tracker_api.api.schemas import (
    JobNoteCreate,
    JobNoteListResponse,
    JobNoteResponse,
    JobResponse,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.validation import BIGINT_MAX, JobId, JobNoteId
from job_tracker_api.services.jobs import JobService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

JobServiceDep = Annotated[JobService, Depends(get_job_service)]

JobIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
NoteIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]


@router.put(
    "/api/jobs/{job_id:int}/favorite",
    response_model=JobResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def favorite_job(job_id: JobIdPath, service: JobServiceDep) -> JobResponse:
    return JobResponse.model_validate(service.set_favorite(JobId(job_id), True))


@router.delete(
    "/api/jobs/{job_id:int}/favorite",
    response_model=JobResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def unfavorite_job(job_id: JobIdPath, service: JobServiceDep) -> JobResponse:
    return JobResponse.model_validate(service.set_favorite(JobId(job_id), False))


@router.post(
    "/api/jobs/{job_id:int}/discard",
    response_model=JobResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def discard_job(job_id: JobIdPath, service: JobServiceDep) -> JobResponse:
    return JobResponse.model_validate(service.discard(JobId(job_id)))


@router.post(
    "/api/jobs/{job_id:int}/restore",
    response_model=JobResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def restore_job(job_id: JobIdPath, service: JobServiceDep) -> JobResponse:
    return JobResponse.model_validate(service.restore(JobId(job_id)))


@router.get(
    "/api/jobs/{job_id:int}/notes",
    response_model=JobNoteListResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def list_job_notes(job_id: JobIdPath, service: JobServiceDep) -> JobNoteListResponse:
    notes = service.list_notes(JobId(job_id))
    return JobNoteListResponse(notes=tuple(JobNoteResponse.model_validate(note) for note in notes))


@router.post(
    "/api/jobs/{job_id:int}/notes",
    status_code=status.HTTP_201_CREATED,
    response_model=JobNoteResponse,
    responses=error_response_docs(400, 401, 404, 413, 422, 500),
)
def add_job_note(job_id: JobIdPath, body: JobNoteCreate, service: JobServiceDep) -> JobNoteResponse:
    note = service.add_note(JobId(job_id), body.body)
    return JobNoteResponse.model_validate(note)


@router.delete(
    "/api/notes/{note_id:int}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_response_docs(401, 404, 422, 500),
)
def delete_job_note(note_id: NoteIdPath, service: JobServiceDep) -> Response:
    service.delete_note(JobNoteId(note_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)

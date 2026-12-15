"""Match endpoints: runtime scoring, never persisted (ADR 0015)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from job_tracker_api.api.dependencies import get_match_service, require_api_key
from job_tracker_api.api.routes.resumes import document_to_content
from job_tracker_api.api.schemas import (
    MatchRankRequest,
    MatchRankResponse,
    MatchRequest,
    MatchResponse,
    RankedMatchSchema,
    error_response_docs,
)
from job_tracker_api.api.schemas.jobs import job_create_to_draft
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.matching import DEFAULT_MATCH_ALGORITHM, MatchAlgorithm
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    ApplicationId,
    JobId,
)
from job_tracker_api.services.matching import MatchService, RankJobsOptions

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

MatchServiceDep = Annotated[MatchService, Depends(get_match_service)]
JobIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
ApplicationIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
AlgorithmQuery = Annotated[MatchAlgorithm, Query()]
ApplicationIdQuery = Annotated[int | None, Query(alias="applicationId", ge=1, le=BIGINT_MAX)]
LocaleQuery = Annotated[str | None, Query()]


@dataclass(frozen=True, slots=True)
class _MatchOptions:
    algorithm: MatchAlgorithm
    application_id: int | None
    locale: str | None


def _match_options(
    algorithm: AlgorithmQuery = DEFAULT_MATCH_ALGORITHM,
    application_id: ApplicationIdQuery = None,
    locale: LocaleQuery = None,
) -> _MatchOptions:
    return _MatchOptions(algorithm=algorithm, application_id=application_id, locale=locale)


MatchOptionsDep = Annotated[_MatchOptions, Depends(_match_options)]


@router.get(
    "/api/jobs/{job_id:int}/match",
    response_model=MatchResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def match_job(
    job_id: JobIdPath,
    service: MatchServiceDep,
    options: MatchOptionsDep,
) -> MatchResponse:
    result = service.match_job(
        JobId(job_id),
        algorithm=options.algorithm,
        application_id=(
            ApplicationId(options.application_id) if options.application_id is not None else None
        ),
        locale=options.locale,
    )
    return MatchResponse.model_validate(result)


@router.get(
    "/api/applications/{application_id:int}/match",
    response_model=MatchResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def match_application(
    application_id: ApplicationIdPath,
    service: MatchServiceDep,
    algorithm: AlgorithmQuery = DEFAULT_MATCH_ALGORITHM,
    locale: LocaleQuery = None,
) -> MatchResponse:
    result = service.match_application(
        ApplicationId(application_id), algorithm=algorithm, locale=locale
    )
    return MatchResponse.model_validate(result)


@router.post(
    "/api/match",
    response_model=MatchResponse,
    responses=error_response_docs(400, 401, 413, 422, 500),
)
def match_inline(body: MatchRequest, service: MatchServiceDep) -> MatchResponse:
    result = service.match_inline(
        job_create_to_draft(body.job),
        document_to_content(body.resume),
        algorithm=body.algorithm,
    )
    return MatchResponse.model_validate(result)


@router.post(
    "/api/match/rank",
    response_model=MatchRankResponse,
    responses=error_response_docs(400, 401, 404, 413, 422, 500),
)
def rank_jobs(body: MatchRankRequest, service: MatchServiceDep) -> MatchRankResponse:
    results = service.rank_jobs(
        tuple(JobId(job_id) for job_id in body.job_ids),
        options=RankJobsOptions(
            algorithm=body.algorithm,
            application_id=(
                ApplicationId(body.application_id) if body.application_id is not None else None
            ),
            locale=body.locale,
        ),
    )
    return MatchRankResponse(
        results=[
            RankedMatchSchema(
                job_id=int(item.job_id),
                result=MatchResponse.model_validate(item.result),
            )
            for item in results
        ]
    )

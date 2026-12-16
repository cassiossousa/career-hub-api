"""Match request/response schemas: runtime scores, never persisted."""

from __future__ import annotations

from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import (
    ApiModel,
    JsonId,
    JsonInt,
    OptJsonInt,
    str_enum,
)
from job_tracker_api.api.schemas.jobs import JobCreate
from job_tracker_api.api.schemas.resumes import ResumeDocument
from job_tracker_api.domain.job_types import MATCH_SCORE_MAX, MATCH_SCORE_MIN
from job_tracker_api.domain.matching import (
    MAX_RANK_JOB_IDS,
    MatchAlgorithm,
    MatchBaselineKind,
)
from job_tracker_api.domain.validation import ID_MAX


class MatchRequest(ApiModel):
    """POST /api/match body: inline job posting + resume document."""

    algorithm: Annotated[MatchAlgorithm, BeforeValidator(str_enum(MatchAlgorithm))] = (
        MatchAlgorithm.HYBRID
    )
    job: JobCreate
    resume: ResumeDocument


class MatchBaselineSchema(ApiModel):
    kind: MatchBaselineKind
    locale: str | None
    application_id: int | None


class RequirementMatchSchema(ApiModel):
    text: str
    weight: int
    matched: bool
    score: int


class MatchResponse(ApiModel):
    score: int = Field(ge=MATCH_SCORE_MIN, le=MATCH_SCORE_MAX)
    algorithm: Annotated[MatchAlgorithm, BeforeValidator(str_enum(MatchAlgorithm))]
    baseline: MatchBaselineSchema
    components: dict[str, int]
    matched_terms: tuple[str, ...]
    missing_terms: tuple[str, ...]
    requirements: tuple[RequirementMatchSchema, ...]


class MatchRankRequest(ApiModel):
    """POST /api/match/rank body: bulk-score an explicit set of job ids."""

    algorithm: Annotated[MatchAlgorithm, BeforeValidator(str_enum(MatchAlgorithm))] = (
        MatchAlgorithm.HYBRID
    )
    application_id: OptJsonInt = Field(default=None, ge=1, le=ID_MAX)
    locale: str | None = None
    job_ids: list[JsonId] = Field(min_length=1, max_length=MAX_RANK_JOB_IDS)


class RankedMatchSchema(ApiModel):
    job_id: JsonInt
    result: MatchResponse


class MatchRankResponse(ApiModel):
    """Bulk ranking: best score first, job id ascending on ties."""

    results: list[RankedMatchSchema]

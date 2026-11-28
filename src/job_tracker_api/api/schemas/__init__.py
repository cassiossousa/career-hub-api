"""API schemas package: re-exports keep ``api.schemas`` import paths stable."""

from __future__ import annotations

from job_tracker_api.api.schemas.applications import (
    ApplicationCreate,
    ApplicationEventListResponse,
    ApplicationEventResponse,
    ApplicationListResponse,
    ApplicationPatch,
    ApplicationResponse,
)
from job_tracker_api.api.schemas.apply_runs import (
    ApplyArtifactResponse,
    ApplyFormFieldResponse,
    ApplyRunListResponse,
    ApplyRunRedraft,
    ApplyRunResponse,
    ApplyRunReview,
    ProposedAnswerResponse,
)
from job_tracker_api.api.schemas.common import (
    ApiModel,
    ErrorBody,
    ErrorDetail,
    ErrorResponse,
    HealthResponse,
    JsonId,
    JsonInt,
    error_response_docs,
)
from job_tracker_api.api.schemas.contacts import (
    ApplicationContactResponse,
    ContactCreate,
    ContactListResponse,
    ContactPatch,
    ContactResponse,
)
from job_tracker_api.api.schemas.cover_letters import (
    CoverLetterResponse,
    CoverLetterUpsert,
)
from job_tracker_api.api.schemas.filter_presets import (
    FilterPresetCreate,
    FilterPresetListResponse,
    FilterPresetPatch,
    FilterPresetResponse,
)
from job_tracker_api.api.schemas.ingestion import (
    FilterReevaluationRequest,
    FilterReevaluationResponse,
    IngestionRunCreate,
    IngestionRunListResponse,
    IngestionRunResponse,
)
from job_tracker_api.api.schemas.interviews import (
    InterviewCreate,
    InterviewListResponse,
    InterviewPatch,
    InterviewResponse,
)
from job_tracker_api.api.schemas.job_dedup import (
    DuplicateGroupListResponse,
    DuplicateGroupSchema,
)
from job_tracker_api.api.schemas.jobs import (
    JobCreate,
    JobListResponse,
    JobPatch,
    JobResponse,
    JobStatsResponse,
    RequirementSchema,
)
from job_tracker_api.api.schemas.matching import (
    MatchRankRequest,
    MatchRankResponse,
    MatchRequest,
    MatchResponse,
    RankedMatchSchema,
)
from job_tracker_api.api.schemas.offers import (
    OfferCreate,
    OfferListResponse,
    OfferPatch,
    OfferResponse,
)
from job_tracker_api.api.schemas.portfolio import (
    PortfolioDocument,
    PortfolioLanguagePublicResponse,
    PortfolioLanguagesResponse,
    PortfolioResponse,
)
from job_tracker_api.api.schemas.profile_facts import (
    ProfileFactListResponse,
    ProfileFactResponse,
    ProfileFactUpsert,
)
from job_tracker_api.api.schemas.resume_tailoring import (
    TailoredResumeResponse,
    TailoringSuggestionsResponse,
)
from job_tracker_api.api.schemas.resumes import (
    ResumeCreate,
    ResumeDocument,
    ResumeListResponse,
    ResumeResponse,
)
from job_tracker_api.api.schemas.skills import (
    DerivedSkillGroupResponse,
    DerivedSkillResponse,
    SkillCreate,
    SkillEvidenceResponse,
    SkillGroupLabelsListResponse,
    SkillGroupLabelsResponse,
    SkillGroupLabelsUpdate,
    SkillListResponse,
    SkillPatch,
    SkillResponse,
    SkillsDerivationResponse,
)

__all__ = [
    "ApiModel",
    "ApplicationContactResponse",
    "ApplicationCreate",
    "ApplicationEventListResponse",
    "ApplicationEventResponse",
    "ApplicationListResponse",
    "ApplicationPatch",
    "ApplicationResponse",
    "ApplyArtifactResponse",
    "ApplyFormFieldResponse",
    "ApplyRunListResponse",
    "ApplyRunRedraft",
    "ApplyRunResponse",
    "ApplyRunReview",
    "ContactCreate",
    "ContactListResponse",
    "ContactPatch",
    "ContactResponse",
    "CoverLetterResponse",
    "CoverLetterUpsert",
    "DerivedSkillGroupResponse",
    "DerivedSkillResponse",
    "DuplicateGroupListResponse",
    "DuplicateGroupSchema",
    "ErrorBody",
    "ErrorDetail",
    "ErrorResponse",
    "FilterPresetCreate",
    "FilterPresetListResponse",
    "FilterPresetPatch",
    "FilterPresetResponse",
    "FilterReevaluationRequest",
    "FilterReevaluationResponse",
    "HealthResponse",
    "IngestionRunCreate",
    "IngestionRunListResponse",
    "IngestionRunResponse",
    "InterviewCreate",
    "InterviewListResponse",
    "InterviewPatch",
    "InterviewResponse",
    "JobCreate",
    "JobListResponse",
    "JobPatch",
    "JobResponse",
    "JobStatsResponse",
    "JsonId",
    "JsonInt",
    "MatchRankRequest",
    "MatchRankResponse",
    "MatchRequest",
    "MatchResponse",
    "OfferCreate",
    "OfferListResponse",
    "OfferPatch",
    "OfferResponse",
    "PortfolioDocument",
    "PortfolioLanguagePublicResponse",
    "PortfolioLanguagesResponse",
    "PortfolioResponse",
    "ProfileFactListResponse",
    "ProfileFactResponse",
    "ProfileFactUpsert",
    "ProposedAnswerResponse",
    "RankedMatchSchema",
    "RequirementSchema",
    "ResumeCreate",
    "ResumeDocument",
    "ResumeListResponse",
    "ResumeResponse",
    "SkillCreate",
    "SkillEvidenceResponse",
    "SkillGroupLabelsListResponse",
    "SkillGroupLabelsResponse",
    "SkillGroupLabelsUpdate",
    "SkillListResponse",
    "SkillPatch",
    "SkillResponse",
    "SkillsDerivationResponse",
    "TailoredResumeResponse",
    "TailoringSuggestionsResponse",
    "error_response_docs",
]

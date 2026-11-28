"""Resume document request/response schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from job_tracker_api.api.schemas.common import ApiModel, JsonInt, OptJsonInt
from job_tracker_api.api.schemas.portfolio import (
    ExperienceEntrySchema,
    LocaleSchema,
    PortfolioBasicsSchema,
    ProjectEntrySchema,
    SkillGroupSchema,
    TextSchema,
)
from job_tracker_api.domain.portfolio import (
    MAX_EXPERIENCE_ENTRIES,
    MAX_PROJECTS,
    MAX_SKILL_GROUPS,
)
from job_tracker_api.domain.resume_entries import (
    CERT_YEAR_MAX,
    CERT_YEAR_MIN,
    CERTIFICATION_ISSUER_MAX_LENGTH,
    CERTIFICATION_NAME_MAX_LENGTH,
    CERTIFICATION_URL_MAX_LENGTH,
    EDUCATION_DETAILS_MAX_LENGTH,
    INSTITUTION_MAX_LENGTH,
    LANGUAGE_NAME_MAX_LENGTH,
    LANGUAGE_PROFICIENCY_MAX_LENGTH,
    MAX_CERTIFICATIONS,
    MAX_EDUCATION_ENTRIES,
    MAX_LANGUAGES,
)
from job_tracker_api.domain.resume_schema import RESUME_SCHEMA_VERSION
from job_tracker_api.domain.validation import ID_MAX

_MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"


class EducationEntrySchema(ApiModel):
    institution: str = Field(min_length=1, max_length=INSTITUTION_MAX_LENGTH)
    degree: TextSchema
    field_of_study: TextSchema | None = None
    start: str | None = Field(default=None, min_length=1, max_length=7, pattern=_MONTH)
    end: str | None = Field(default=None, min_length=1, max_length=7, pattern=_MONTH)
    details: str | None = Field(default=None, max_length=EDUCATION_DETAILS_MAX_LENGTH)


class CertificationEntrySchema(ApiModel):
    name: str = Field(min_length=1, max_length=CERTIFICATION_NAME_MAX_LENGTH)
    issuer: str | None = Field(default=None, max_length=CERTIFICATION_ISSUER_MAX_LENGTH)
    year: OptJsonInt = Field(default=None, ge=CERT_YEAR_MIN, le=CERT_YEAR_MAX)
    url: str | None = Field(default=None, max_length=CERTIFICATION_URL_MAX_LENGTH)


class LanguageEntrySchema(ApiModel):
    name: str = Field(min_length=1, max_length=LANGUAGE_NAME_MAX_LENGTH)
    proficiency: str | None = Field(default=None, max_length=LANGUAGE_PROFICIENCY_MAX_LENGTH)


class ResumeDocument(ApiModel):
    """Resume content body: one locale's full JSONB document (no Markdown)."""

    locale: LocaleSchema
    summary: TextSchema
    basics: PortfolioBasicsSchema
    experience: list[ExperienceEntrySchema] = Field(
        default_factory=list, max_length=MAX_EXPERIENCE_ENTRIES
    )
    skill_groups: list[SkillGroupSchema] = Field(default_factory=list, max_length=MAX_SKILL_GROUPS)
    projects: list[ProjectEntrySchema] = Field(default_factory=list, max_length=MAX_PROJECTS)
    education: list[EducationEntrySchema] = Field(
        default_factory=list, max_length=MAX_EDUCATION_ENTRIES
    )
    certifications: list[CertificationEntrySchema] = Field(
        default_factory=list, max_length=MAX_CERTIFICATIONS
    )
    languages: list[LanguageEntrySchema] = Field(default_factory=list, max_length=MAX_LANGUAGES)
    schema_version: int = Field(default=RESUME_SCHEMA_VERSION, ge=0, le=RESUME_SCHEMA_VERSION)


class ResumeCreate(ResumeDocument):
    """POST /api/resumes body: target application + document."""

    application_id: JsonInt = Field(ge=1, le=ID_MAX)


class ResumeResponse(ResumeDocument):
    id: int
    application_id: int
    submitted_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ResumeListResponse(ApiModel):
    resumes: list[ResumeResponse]
    total: int

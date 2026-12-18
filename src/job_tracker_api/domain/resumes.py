"""Resume document domain types: per-application tailored resume as JSON.

A resume is a validated JSON document (never Markdown) authored by the user
or generated externally — the API's job is validation and storage. One
resume per application; editable while the application is ``saved`` and
frozen once it is submitted. Entry types and their bounds live in
below. See
``.agents/context/0011-resume-document.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from job_tracker_api.domain.portfolio import (
    MAX_EXPERIENCE_ENTRIES,
    MAX_PROJECTS,
    MAX_SKILL_GROUPS,
    ExperienceEntry,
    PortfolioBasics,
    ProjectEntry,
    SkillGroup,
)
from job_tracker_api.domain.resume_schema import (
    RESUME_SCHEMA_VERSION,
    migrate_resume_document,
    schema_version_of,
)
from job_tracker_api.domain.validation import (
    TEXT_MAX_LENGTH,
    ApplicationId,
    DomainValidationError,
    ResumeId,
    as_mapping,
    as_opt_int,
    clean_locale,
    clean_optional_text,
    clean_text,
    entries_from,
    validate_month,
)

__all__ = [
    "Resume",
    "ResumeContent",
    "ResumeDraft",
    "ResumeLockedError",
    "ResumeNotFoundError",
    "ResumeRepository",
]


class ResumeNotFoundError(LookupError):
    """Raised when a referenced resume does not exist."""


class ResumeLockedError(ValueError):
    """Raised when editing a resume whose application was already submitted."""


def _require_aware(value: datetime | None, *, field: str) -> None:
    if value is not None and value.tzinfo is None:
        raise DomainValidationError(f"{field} must be timezone-aware")


def _require_resume_bounds(content: ResumeContent) -> None:
    for value, limit, name, unit in (
        (content.experience, MAX_EXPERIENCE_ENTRIES, "experience", "entries"),
        (content.education, MAX_EDUCATION_ENTRIES, "education", "entries"),
        (content.skill_groups, MAX_SKILL_GROUPS, "skill_groups", "groups"),
        (content.certifications, MAX_CERTIFICATIONS, "certifications", "entries"),
        (content.projects, MAX_PROJECTS, "projects", "entries"),
        (content.languages, MAX_LANGUAGES, "languages", "entries"),
    ):
        if len(value) > limit:
            raise DomainValidationError(f"{name} must have at most {limit} {unit}")


def _require_schema_version(value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise DomainValidationError("schema_version must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class ResumeContent:
    """The JSONB document: one locale's resume, minus row identity/timestamps.

    ``schema_version`` declares which resume-document schema the payload
    conforms to (see ``domain.resume_schema``); ``from_dict`` migrates
    older payloads forward, so reads always yield the current version.
    """

    locale: str
    summary: str
    basics: PortfolioBasics
    experience: tuple[ExperienceEntry, ...] = ()
    education: tuple[EducationEntry, ...] = ()
    skill_groups: tuple[SkillGroup, ...] = ()
    certifications: tuple[CertificationEntry, ...] = ()
    projects: tuple[ProjectEntry, ...] = ()
    languages: tuple[LanguageEntry, ...] = ()
    schema_version: int = RESUME_SCHEMA_VERSION

    def __post_init__(self) -> None:
        object.__setattr__(self, "locale", clean_locale(self.locale))
        object.__setattr__(
            self,
            "summary",
            clean_text(self.summary, field="summary", max_length=TEXT_MAX_LENGTH),
        )
        _require_resume_bounds(self)
        _require_schema_version(self.schema_version)

    def to_dict(self) -> dict[str, object]:
        return {
            "locale": self.locale,
            "summary": self.summary,
            "basics": self.basics.to_dict(),
            "experience": [entry.to_dict() for entry in self.experience],
            "education": [entry.to_dict() for entry in self.education],
            "skill_groups": [group.to_dict() for group in self.skill_groups],
            "certifications": [entry.to_dict() for entry in self.certifications],
            "projects": [project.to_dict() for project in self.projects],
            "languages": [entry.to_dict() for entry in self.languages],
            "schema_version": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> ResumeContent:
        # ``skill_groups`` is derived output, not stored input: legacy
        # curated values are tolerated and discarded; readers re-derive on
        # every read (see ``infrastructure.derived_content``).
        migrated = migrate_resume_document(data)
        return cls(
            locale=str(migrated["locale"]),
            summary=str(migrated["summary"]),
            basics=PortfolioBasics.from_dict(as_mapping(migrated["basics"])),
            experience=entries_from(migrated.get("experience"), ExperienceEntry.from_dict),
            education=entries_from(migrated.get("education"), EducationEntry.from_dict),
            certifications=entries_from(
                migrated.get("certifications"), CertificationEntry.from_dict
            ),
            projects=entries_from(migrated.get("projects"), ProjectEntry.from_dict),
            languages=entries_from(migrated.get("languages"), LanguageEntry.from_dict),
            schema_version=schema_version_of(migrated),
        )


@dataclass(frozen=True, slots=True)
class Resume:
    """Persisted resume entity, owned 1:1 by an application."""

    id: ResumeId
    application_id: ApplicationId
    content: ResumeContent
    submitted_at: datetime | None
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        _require_aware(self.submitted_at, field="submitted_at")
        _require_aware(self.created_at, field="created_at")
        _require_aware(self.updated_at, field="updated_at")


@dataclass(frozen=True, slots=True)
class ResumeDraft:
    """Validated input for creating the resume of an application."""

    application_id: ApplicationId
    content: ResumeContent


class ResumeRepository(Protocol):
    """Persistence contract used by the resume service."""

    def get(self, resume_id: ResumeId) -> Resume | None:
        """Return a single resume by id, or None."""
        ...

    def get_by_application(self, application_id: ApplicationId) -> Resume | None:
        """Return the resume owned by an application, or None."""
        ...

    def list(self, *, limit: int, offset: int) -> tuple[list[Resume], int]:
        """Return resumes newest first."""
        ...

    def upsert_for_application(
        self,
        application_id: ApplicationId,
        content: ResumeContent,
        *,
        submitted: bool,
    ) -> Resume:
        """Insert or replace the application's resume document."""
        ...

    def mark_submitted(self, application_id: ApplicationId) -> None:
        """Stamp ``submitted_at`` once; never clears an existing stamp."""
        ...


# --- resume entries ---------------------------------------------------------


INSTITUTION_MAX_LENGTH = 200
EDUCATION_DETAILS_MAX_LENGTH = 2000
MAX_EDUCATION_ENTRIES = 50
CERTIFICATION_NAME_MAX_LENGTH = 200
CERTIFICATION_ISSUER_MAX_LENGTH = 200
CERTIFICATION_URL_MAX_LENGTH = 2000
CERT_YEAR_MIN = 1900
CERT_YEAR_MAX = 2100
MAX_CERTIFICATIONS = 50
LANGUAGE_NAME_MAX_LENGTH = 100
LANGUAGE_PROFICIENCY_MAX_LENGTH = 100
MAX_LANGUAGES = 50

__all__ = [
    "CERTIFICATION_ISSUER_MAX_LENGTH",
    "CERTIFICATION_NAME_MAX_LENGTH",
    "CERTIFICATION_URL_MAX_LENGTH",
    "CERT_YEAR_MAX",
    "CERT_YEAR_MIN",
    "EDUCATION_DETAILS_MAX_LENGTH",
    "INSTITUTION_MAX_LENGTH",
    "LANGUAGE_NAME_MAX_LENGTH",
    "LANGUAGE_PROFICIENCY_MAX_LENGTH",
    "MAX_CERTIFICATIONS",
    "MAX_EDUCATION_ENTRIES",
    "MAX_LANGUAGES",
    "CertificationEntry",
    "EducationEntry",
    "LanguageEntry",
]


@dataclass(frozen=True, slots=True)
class EducationEntry:
    """A degree/diploma entry on the resume."""

    institution: str
    degree: str
    field_of_study: str | None = None
    start: str | None = None
    end: str | None = None
    details: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "institution",
            clean_text(self.institution, field="institution", max_length=INSTITUTION_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "degree",
            clean_text(self.degree, field="degree", max_length=TEXT_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "field_of_study",
            clean_optional_text(
                self.field_of_study, field="field of study", max_length=TEXT_MAX_LENGTH
            ),
        )
        if self.start is not None:
            object.__setattr__(self, "start", validate_month(self.start, field_name="start"))
        if self.end is not None:
            object.__setattr__(self, "end", validate_month(self.end, field_name="end"))
            if self.start is not None and self.start > self.end:
                raise DomainValidationError("start must not be after end")
        object.__setattr__(
            self,
            "details",
            clean_optional_text(
                self.details, field="education details", max_length=EDUCATION_DETAILS_MAX_LENGTH
            ),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "institution": self.institution,
            "degree": self.degree,
            "field_of_study": self.field_of_study,
            "start": self.start,
            "end": self.end,
            "details": self.details,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> EducationEntry:
        raw_field = data.get("field_of_study")
        raw_start = data.get("start")
        return cls(
            institution=str(data["institution"]),
            degree=str(data["degree"]),
            field_of_study=raw_field if isinstance(raw_field, str) else None,
            start=str(raw_start) if raw_start is not None else None,
            end=str(data["end"]) if data.get("end") is not None else None,
            details=str(data["details"]) if data.get("details") is not None else None,
        )


@dataclass(frozen=True, slots=True)
class CertificationEntry:
    """A certification or credential on the resume."""

    name: str
    issuer: str | None = None
    year: int | None = None
    url: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "name",
            clean_text(
                self.name, field="certification name", max_length=CERTIFICATION_NAME_MAX_LENGTH
            ),
        )
        object.__setattr__(
            self,
            "issuer",
            clean_optional_text(
                self.issuer,
                field="certification issuer",
                max_length=CERTIFICATION_ISSUER_MAX_LENGTH,
            ),
        )
        object.__setattr__(
            self,
            "url",
            clean_optional_text(
                self.url, field="certification url", max_length=CERTIFICATION_URL_MAX_LENGTH
            ),
        )
        if self.year is not None:
            if isinstance(self.year, bool) or not CERT_YEAR_MIN <= int(self.year) <= CERT_YEAR_MAX:
                raise DomainValidationError(
                    f"certification year must be between {CERT_YEAR_MIN} and {CERT_YEAR_MAX}"
                )
            object.__setattr__(self, "year", int(self.year))

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "issuer": self.issuer,
            "year": self.year,
            "url": self.url,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> CertificationEntry:
        return cls(
            name=str(data["name"]),
            issuer=str(data["issuer"]) if data.get("issuer") is not None else None,
            year=as_opt_int(data.get("year")),
            url=str(data["url"]) if data.get("url") is not None else None,
        )


@dataclass(frozen=True, slots=True)
class LanguageEntry:
    """A spoken language on the resume."""

    name: str
    proficiency: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "name",
            clean_text(self.name, field="language name", max_length=LANGUAGE_NAME_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "proficiency",
            clean_optional_text(
                self.proficiency,
                field="language proficiency",
                max_length=LANGUAGE_PROFICIENCY_MAX_LENGTH,
            ),
        )

    def to_dict(self) -> dict[str, object]:
        return {"name": self.name, "proficiency": self.proficiency}

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> LanguageEntry:
        return cls(
            name=str(data["name"]),
            proficiency=(str(data["proficiency"]) if data.get("proficiency") is not None else None),
        )

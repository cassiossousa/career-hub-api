"""Resume document domain types: per-application tailored resume as JSON.

A resume is a validated JSON document (never Markdown) authored by the user
or generated externally — the API's job is validation and storage. One
resume per application; editable while the application is ``saved`` and
frozen once it is submitted. Entry types and their bounds live in
``resume_entries.py`` — import them from there. See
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
from job_tracker_api.domain.resume_entries import (
    MAX_CERTIFICATIONS,
    MAX_EDUCATION_ENTRIES,
    MAX_LANGUAGES,
    CertificationEntry,
    EducationEntry,
    LanguageEntry,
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
    clean_locale,
    clean_text,
    entries_from,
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
        if len(self.experience) > MAX_EXPERIENCE_ENTRIES:
            raise DomainValidationError(
                f"experience must have at most {MAX_EXPERIENCE_ENTRIES} entries"
            )
        if len(self.education) > MAX_EDUCATION_ENTRIES:
            raise DomainValidationError(
                f"education must have at most {MAX_EDUCATION_ENTRIES} entries"
            )
        if len(self.skill_groups) > MAX_SKILL_GROUPS:
            raise DomainValidationError(f"skill_groups must have at most {MAX_SKILL_GROUPS} groups")
        if len(self.certifications) > MAX_CERTIFICATIONS:
            raise DomainValidationError(
                f"certifications must have at most {MAX_CERTIFICATIONS} entries"
            )
        if len(self.projects) > MAX_PROJECTS:
            raise DomainValidationError(f"projects must have at most {MAX_PROJECTS} entries")
        if len(self.languages) > MAX_LANGUAGES:
            raise DomainValidationError(f"languages must have at most {MAX_LANGUAGES} entries")
        if (
            isinstance(self.schema_version, bool)
            or not isinstance(self.schema_version, int)
            or self.schema_version < 0
        ):
            raise DomainValidationError("schema_version must be a non-negative integer")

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
        migrated = migrate_resume_document(data)
        return cls(
            locale=str(migrated["locale"]),
            summary=str(migrated["summary"]),
            basics=PortfolioBasics.from_dict(as_mapping(migrated["basics"])),
            experience=entries_from(migrated.get("experience"), ExperienceEntry.from_dict),
            education=entries_from(migrated.get("education"), EducationEntry.from_dict),
            skill_groups=entries_from(migrated.get("skill_groups"), SkillGroup.from_dict),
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

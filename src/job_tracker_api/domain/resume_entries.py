"""Resume sub-document entries: education, certifications, languages.

Leaf types re-exported through ``domain.resumes`` so existing import paths
stay stable. See ``.agents/context/0011-resume-document.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from job_tracker_api.domain.validation import (
    TEXT_MAX_LENGTH,
    DomainValidationError,
    as_opt_int,
    clean_optional_text,
    clean_text,
    validate_month,
)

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

"""Portfolio experience leaf types: bullets and work-experience entries.

Split from ``portfolio_content`` to keep modules under the length cap; the
profile header, links, and skill groups stay there. See
``.agents/context/0010-job-tracker-domain.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from job_tracker_api.domain.portfolio_content import (
    COMPANY_MAX_LENGTH,
    ITEM_MAX_LENGTH,
    MAX_BULLETS_PER_ENTRY,
    _as_str_list,
    _clean_items,
)
from job_tracker_api.domain.validation import (
    TEXT_MAX_LENGTH,
    DomainValidationError,
    clean_optional_text,
    clean_text,
    entries_from,
    validate_month,
)


@dataclass(frozen=True, slots=True)
class ExperienceBullet:
    """One bullet of work experience with resolved skill tags."""

    text: str
    skills: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "text",
            clean_text(self.text, field="bullet text", max_length=TEXT_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "skills",
            _clean_items(self.skills, field_name="skill", max_length=ITEM_MAX_LENGTH),
        )

    def to_dict(self) -> dict[str, object]:
        return {"text": self.text, "skills": list(self.skills)}

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> ExperienceBullet:
        return cls(
            text=str(data["text"]),
            skills=_as_str_list(data.get("skills")),
        )


@dataclass(frozen=True, slots=True)
class ExperienceEntry:
    """A work-experience entry (company + role + localized bullets)."""

    company: str
    role: str
    location: str | None
    start: str
    end: str | None
    present: bool = False
    bullets: tuple[ExperienceBullet, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "start", validate_month(self.start, field_name="start"))
        if self.end is not None:
            object.__setattr__(self, "end", validate_month(self.end, field_name="end"))
            if self.start > self.end:
                raise DomainValidationError("start must not be after end")
            if self.present:
                raise DomainValidationError("present must be false when end is set")
        if len(self.bullets) > MAX_BULLETS_PER_ENTRY:
            raise DomainValidationError(f"bullets must have at most {MAX_BULLETS_PER_ENTRY} items")
        object.__setattr__(self, "bullets", tuple(self.bullets))
        for name, value, max_length in (
            ("company", self.company, COMPANY_MAX_LENGTH),
            ("role", self.role, TEXT_MAX_LENGTH),
        ):
            object.__setattr__(self, name, clean_text(value, field=name, max_length=max_length))
        object.__setattr__(
            self,
            "location",
            clean_optional_text(self.location, field="location", max_length=TEXT_MAX_LENGTH),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "company": self.company,
            "role": self.role,
            "location": self.location,
            "start": self.start,
            "end": self.end,
            "present": self.present,
            "bullets": [bullet.to_dict() for bullet in self.bullets],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> ExperienceEntry:
        raw_location = data.get("location")
        raw_end = data.get("end")
        end = str(raw_end) if raw_end is not None else None
        raw_present = data.get("present")
        # Absent/None means "unset" (pre-flag documents): preserve the legacy
        # "end: null renders as ongoing" semantics by inferring from end.
        present = raw_present if isinstance(raw_present, bool) else end is None
        return cls(
            company=str(data["company"]),
            role=str(data["role"]),
            location=raw_location if isinstance(raw_location, str) else None,
            start=str(data["start"]),
            end=end,
            present=present,
            bullets=entries_from(data.get("bullets"), ExperienceBullet.from_dict),
        )

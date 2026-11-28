"""Portfolio job-matching filters: entity-level, locale-independent config.

Re-exported through ``domain.portfolio`` so existing import paths stay
stable. See ``.agents/context/0012-single-locale-documents.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from job_tracker_api.domain.jobs import JobArea, JobLevel
from job_tracker_api.domain.portfolio_content import _as_str_list, _clean_items
from job_tracker_api.domain.validation import DomainValidationError, as_enum_tuple

MAX_FILTER_LOCATIONS = 50
MAX_FILTER_LOCATION_LENGTH = 200

__all__ = [
    "MAX_FILTER_LOCATIONS",
    "MAX_FILTER_LOCATION_LENGTH",
    "PortfolioFilters",
]


@dataclass(frozen=True, slots=True)
class PortfolioFilters:
    """Stored default filter rules for job matching."""

    levels: tuple[JobLevel, ...] = ()
    areas: tuple[JobArea, ...] = ()
    locations: tuple[str, ...] = ()
    remote_only: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "levels", as_enum_tuple(self.levels, JobLevel))
        object.__setattr__(self, "areas", as_enum_tuple(self.areas, JobArea))
        if len(self.locations) > MAX_FILTER_LOCATIONS:
            raise DomainValidationError(f"locations must have at most {MAX_FILTER_LOCATIONS} items")
        object.__setattr__(
            self,
            "locations",
            _clean_items(
                self.locations,
                field_name="location",
                max_length=MAX_FILTER_LOCATION_LENGTH,
            ),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "levels": [level.value for level in self.levels],
            "areas": [area.value for area in self.areas],
            "locations": list(self.locations),
            "remote_only": self.remote_only,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> PortfolioFilters:
        return cls(
            levels=tuple(JobLevel(str(item)) for item in _as_str_list(data.get("levels"))),
            areas=tuple(JobArea(str(item)) for item in _as_str_list(data.get("areas"))),
            locations=_as_str_list(data.get("locations")),
            remote_only=bool(data.get("remote_only", False)),
        )

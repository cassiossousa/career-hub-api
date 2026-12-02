"""Job requirement entries: classification enum and weighted requirement.

Split from ``job_documents.py`` to keep write documents under the module
length cap; re-exported there so ``domain.job_documents`` import paths
stay stable.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from job_tracker_api.domain.job_types import (
    DEFAULT_REQUIREMENT_WEIGHT,
    REQUIREMENT_TEXT_MAX_LENGTH,
    REQUIREMENT_WEIGHT_MAX,
    REQUIREMENT_WEIGHT_MIN,
)
from job_tracker_api.domain.validation import DomainValidationError, clean_text


class RequirementClassification(StrEnum):
    """Wilson's 4-tier adherence classification."""

    PROVEN = "proven"
    EQUIVALENT = "equivalent"
    PARTIAL = "partial"
    UNPROVEN = "unproven"


@dataclass(frozen=True, slots=True)
class Requirement:
    """A single job requirement with classification and weight."""

    text: str
    classification: RequirementClassification
    weight: int = DEFAULT_REQUIREMENT_WEIGHT

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "text",
            clean_text(self.text, field="requirement text", max_length=REQUIREMENT_TEXT_MAX_LENGTH),
        )
        if not isinstance(self.classification, RequirementClassification):
            object.__setattr__(
                self, "classification", RequirementClassification(self.classification)
            )
        if not REQUIREMENT_WEIGHT_MIN <= self.weight <= REQUIREMENT_WEIGHT_MAX:
            raise DomainValidationError(
                f"requirement weight must be between "
                f"{REQUIREMENT_WEIGHT_MIN} and {REQUIREMENT_WEIGHT_MAX}"
            )

"""Unit tests for job requirement weight bounds."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.job_requirements import (
    DEFAULT_REQUIREMENT_WEIGHT,
    REQUIREMENT_WEIGHT_MAX,
    REQUIREMENT_WEIGHT_MIN,
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.validation import DomainValidationError


class TestRequirementWeight:
    def test_default_weight(self) -> None:
        assert Requirement(text="x", classification=RequirementClassification.PROVEN).weight == (
            DEFAULT_REQUIREMENT_WEIGHT
        )

    def test_bounds_are_inclusive(self) -> None:
        for weight in (REQUIREMENT_WEIGHT_MIN, REQUIREMENT_WEIGHT_MAX):
            req = Requirement(
                text="x", classification=RequirementClassification.PROVEN, weight=weight
            )
            assert req.weight == weight

    def test_below_min_rejected(self) -> None:
        with pytest.raises(DomainValidationError, match="weight"):
            Requirement(
                text="x",
                classification=RequirementClassification.PROVEN,
                weight=REQUIREMENT_WEIGHT_MIN - 1,
            )

    def test_above_max_rejected(self) -> None:
        with pytest.raises(DomainValidationError, match="weight"):
            Requirement(
                text="x",
                classification=RequirementClassification.PROVEN,
                weight=REQUIREMENT_WEIGHT_MAX + 1,
            )

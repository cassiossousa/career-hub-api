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

    def test_weight_message_reports_bounds(self) -> None:
        with pytest.raises(
            DomainValidationError,
            match="requirement weight must be between 1 and 10",
        ):
            Requirement(text="x", classification=RequirementClassification.PROVEN, weight=0)

    def test_text_max_boundary(self) -> None:
        req = Requirement(text="x" * 500, classification=RequirementClassification.PROVEN)
        assert req.text == "x" * 500

    def test_classification_coerces_string(self) -> None:
        req = Requirement(text="x", classification=RequirementClassification.PROVEN)
        object.__setattr__(req, "classification", "partial")
        Requirement.__post_init__(req)
        assert req.classification is RequirementClassification.PARTIAL
        object.__setattr__(req, "classification", "bogus")
        with pytest.raises(ValueError, match="bogus"):
            Requirement.__post_init__(req)

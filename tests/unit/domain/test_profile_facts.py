"""Unit tests for profile-facts domain types."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.profile_facts import (
    FactCategory,
    ProfileFactDraft,
    clean_fact_key,
)
from job_tracker_api.domain.validation import DomainValidationError


class TestCleanFactKey:
    def test_accepts_lowercase_slug(self) -> None:
        assert clean_fact_key("work_authorization") == "work_authorization"

    def test_normalizes_case_and_whitespace(self) -> None:
        assert clean_fact_key("  Salary_Expectation ") == "salary_expectation"

    def test_rejects_empty(self) -> None:
        with pytest.raises(DomainValidationError):
            clean_fact_key("   ")

    def test_rejects_hyphens_and_uppercase_after_normalization(self) -> None:
        with pytest.raises(DomainValidationError):
            clean_fact_key("work-auth")

    def test_rejects_leading_digit(self) -> None:
        with pytest.raises(DomainValidationError):
            clean_fact_key("2fa_enabled")

    def test_rejects_too_long(self) -> None:
        with pytest.raises(DomainValidationError):
            clean_fact_key("a" * 65)


class TestProfileFactDraft:
    def test_defaults_sensitivity_normal(self) -> None:
        draft = ProfileFactDraft(
            key="requires_sponsorship", category=FactCategory.WORK_AUTHORIZATION, value="No"
        )
        assert draft.sensitivity.value == "normal"

    def test_coerces_string_category_and_sensitivity(self) -> None:
        draft = ProfileFactDraft(
            key="phone",
            category="contact",  # type: ignore[arg-type]
            value="+55 71 99999-0000",
            sensitivity="pii",  # type: ignore[arg-type]
        )
        assert draft.category is FactCategory.CONTACT
        assert draft.sensitivity.value == "pii"

    def test_rejects_blank_value(self) -> None:
        with pytest.raises(DomainValidationError):
            ProfileFactDraft(key="k", category=FactCategory.CONTACT, value="  ")

    def test_rejects_unknown_category(self) -> None:
        with pytest.raises(ValueError, match="bogus"):
            ProfileFactDraft(
                key="k",
                category="bogus",  # type: ignore[arg-type]
                value="v",
            )

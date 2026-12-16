"""Unit tests for apply-form value objects."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.apply_forms import (
    APPLY_FORM_MAX_OPTIONS,
    APPLY_FORM_OPTION_MAX_LENGTH,
    APPLY_FORM_SECTION_MAX_LENGTH,
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    AtsInspection,
    ProposedAnswer,
)
from job_tracker_api.domain.validation import DomainValidationError


class TestApplyFormField:
    def test_defaults(self) -> None:
        field = ApplyFormField(key="email", label="Email")
        assert field.kind is ApplyFormFieldKind.TEXT
        assert field.required is False
        assert field.options == ()
        assert field.section is None

    def test_blank_key_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            ApplyFormField(key="  ", label="Email")

    def test_too_many_options_rejected(self) -> None:
        with pytest.raises(
            DomainValidationError,
            match=rf"^field options must have at most {APPLY_FORM_MAX_OPTIONS} entries$",
        ):
            ApplyFormField(key="q", label="Q", options=tuple(f"o{i}" for i in range(101)))

    def test_blank_option_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            ApplyFormField(key="q", label="Q", options=("ok", "  "))

    def test_section_is_bounded_and_cleaned(self) -> None:
        field = ApplyFormField(key="q", label="Q", section="  Education  ")
        assert field.section == "Education"
        with pytest.raises(
            DomainValidationError,
            match=rf"^field section must be at most {APPLY_FORM_SECTION_MAX_LENGTH} characters$",
        ):
            ApplyFormField(key="q", label="Q", section="x" * (APPLY_FORM_SECTION_MAX_LENGTH + 1))

    def test_kind_coerces_string_at_runtime(self) -> None:
        field = ApplyFormField(key="q", label="Q")
        object.__setattr__(field, "kind", "select")
        ApplyFormField.__post_init__(field)
        assert field.kind is ApplyFormFieldKind.SELECT
        object.__setattr__(field, "kind", "bogus")
        with pytest.raises(ValueError, match="bogus"):
            ApplyFormField.__post_init__(field)

    def test_options_count_boundary(self) -> None:
        field = ApplyFormField(key="q", label="Q", options=tuple(f"o{i}" for i in range(100)))
        assert len(field.options) == 100

    def test_option_length_bounds(self) -> None:
        field = ApplyFormField(key="q", label="Q", options=("x" * 200,))
        assert field.options == ("x" * 200,)
        with pytest.raises(
            DomainValidationError,
            match=rf"^field option must be at most {APPLY_FORM_OPTION_MAX_LENGTH} characters$",
        ):
            ApplyFormField(key="q", label="Q", options=("x" * 201,))


class TestProposedAnswer:
    def test_valid(self) -> None:
        answer = ProposedAnswer("yes", ApplyAnswerSource.FACT, 0.9)
        assert answer.confidence == 0.9

    def test_job_source_answer(self) -> None:
        answer = ProposedAnswer("12000", ApplyAnswerSource.JOB, 0.95)
        assert answer.source is ApplyAnswerSource.JOB
        assert answer.source.value == "job"

    def test_blank_value_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            ProposedAnswer("   ")

    @pytest.mark.parametrize("confidence", [-0.1, 1.1, True])
    def test_bad_confidence_rejected(self, confidence: float) -> None:
        with pytest.raises(DomainValidationError):
            ProposedAnswer("v", confidence=confidence)

    def test_confidence_boundaries_allowed(self) -> None:
        assert ProposedAnswer("v", confidence=0.0).confidence == 0.0
        assert ProposedAnswer("v", confidence=1.0).confidence == 1.0
        with pytest.raises(DomainValidationError, match=r"^confidence must be between 0 and 1$"):
            ProposedAnswer("v", confidence=-0.0001)

    def test_source_coerces_string_at_runtime(self) -> None:
        answer = ProposedAnswer("v")
        object.__setattr__(answer, "source", "fact")
        ProposedAnswer.__post_init__(answer)
        assert answer.source is ApplyAnswerSource.FACT

    def test_value_length_boundary(self) -> None:
        assert ProposedAnswer("x" * 2000).value == "x" * 2000
        with pytest.raises(
            DomainValidationError, match=r"^answer value must be at most 2000 characters$"
        ):
            ProposedAnswer("x" * 2001)
        with pytest.raises(DomainValidationError, match=r"^answer value is required$"):
            ProposedAnswer("   ")


class TestAtsInspection:
    def test_field_count_boundary(self) -> None:
        fields = tuple(ApplyFormField(key=f"q{i}", label=f"Q{i}") for i in range(200))
        assert len(AtsInspection(fields=fields).fields) == 200
        with pytest.raises(DomainValidationError, match="too many fields"):
            AtsInspection(fields=(*fields, ApplyFormField(key="q", label="Q")))

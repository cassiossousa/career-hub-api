"""Unit tests for apply-form value objects."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    AtsFile,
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
        with pytest.raises(DomainValidationError):
            ApplyFormField(key="q", label="Q", options=tuple(f"o{i}" for i in range(101)))

    def test_blank_option_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            ApplyFormField(key="q", label="Q", options=("ok", "  "))


class TestProposedAnswer:
    def test_valid(self) -> None:
        answer = ProposedAnswer("yes", ApplyAnswerSource.FACT, 0.9)
        assert answer.confidence == 0.9

    def test_blank_value_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            ProposedAnswer("   ")

    @pytest.mark.parametrize("confidence", [-0.1, 1.1, True])
    def test_bad_confidence_rejected(self, confidence: float) -> None:
        with pytest.raises(DomainValidationError):
            ProposedAnswer("v", confidence=confidence)


class TestAtsFile:
    def test_empty_data_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            AtsFile(filename="r.txt", content_type="text/plain", data=b"")

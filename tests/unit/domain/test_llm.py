"""Unit tests for domain/llm.py."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.llm import LlmCompletion
from job_tracker_api.domain.validation import DomainValidationError


def test_completion_accepts_valid_accounting() -> None:
    completion = LlmCompletion(text="{}", tokens_in=10, tokens_out=5, model="test-model")
    assert completion.tokens_in == 10
    assert completion.model == "test-model"


@pytest.mark.parametrize("field", ["tokens_in", "tokens_out"])
def test_completion_rejects_negative_tokens(field: str) -> None:
    kwargs = {"text": "{}", "tokens_in": 1, "tokens_out": 1, "model": "m"}
    kwargs[field] = -1
    with pytest.raises(DomainValidationError):
        LlmCompletion(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize("field", ["tokens_in", "tokens_out"])
def test_completion_rejects_bool_tokens(field: str) -> None:
    kwargs = {"text": "{}", "tokens_in": 1, "tokens_out": 1, "model": "m"}
    kwargs[field] = True
    with pytest.raises(DomainValidationError):
        LlmCompletion(**kwargs)  # type: ignore[arg-type]


def test_completion_rejects_blank_model() -> None:
    with pytest.raises(DomainValidationError):
        LlmCompletion(text="{}", tokens_in=0, tokens_out=0, model="  ")


def test_completion_rejects_oversized_text() -> None:
    with pytest.raises(DomainValidationError):
        LlmCompletion(text="x" * 100_001, tokens_in=0, tokens_out=0, model="m")

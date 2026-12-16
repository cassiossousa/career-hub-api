"""LLM gateway: structured completions behind a domain protocol.

The only sanctioned use is drafting free-text job-application answers;
every draft is human-reviewed before submit and every call is audited via
``application_events`` (prompt hash + token counts, never raw prompts).
See ``.agents/context/0031-llm-answer-drafts.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from job_tracker_api.domain.validation import DomainValidationError

LLM_TEXT_MAX_LENGTH = 100_000


class LlmError(RuntimeError):
    """Raised when the LLM provider call or response parsing fails."""


@dataclass(frozen=True, slots=True)
class LlmCompletion:
    """One chat completion: raw text plus accounting for the audit log."""

    text: str
    tokens_in: int
    tokens_out: int
    model: str

    def __post_init__(self) -> None:
        if not isinstance(self.text, str) or len(self.text) > LLM_TEXT_MAX_LENGTH:
            raise DomainValidationError("completion text exceeds the size limit")
        _require_token_count("tokens_in", self.tokens_in)
        _require_token_count("tokens_out", self.tokens_out)
        if not self.model.strip():
            raise DomainValidationError("model must not be blank")


def _require_token_count(name: str, value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise DomainValidationError(f"{name} must be a non-negative integer")


class LlmGateway(Protocol):
    """Provider-agnostic completion contract; implementations live in
    ``infrastructure/llm.py`` and are wired by ``services/factory.py``."""

    def complete(self, *, system: str, user: str, max_tokens: int) -> LlmCompletion:
        """Run one chat completion and return text + token accounting."""
        ...

"""LLM resume tailoring: one audited completion per draft attempt.

Mirrors ``ApplyAnswerDrafter``: a monthly token budget killswitch, a
prompt-hash audit trail (never the raw prompt), and failure-isolated
outcomes — a broken provider or unparseable response returns ``None``
instead of sinking the request. Successful drafts still pass through
``domain.resume_tailoring.validate_tailored_resume`` before persistence.
See ``.agents/context/0035-resume-document-schema.md``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from job_tracker_api.domain.application_events import (
    ApplicationEventDraft,
    ApplicationEventKind,
    ApplicationEventRepository,
)
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.llm import LlmCompletion, LlmGateway
from job_tracker_api.domain.resume_tailoring import TailoringSuggestions
from job_tracker_api.domain.resumes import ResumeContent
from job_tracker_api.domain.validation import ApplicationId, DomainValidationError, as_mapping
from job_tracker_api.services.resume_tailoring_prompts import build_resume_tailoring_prompt

LLM_RESUME_MAX_COMPLETION_TOKENS = 16_000
LLM_EVENT_ERROR_MAX_LENGTH = 200


def _month_start() -> datetime:
    now = datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _extract_json_object(text: str) -> Mapping[str, object]:
    """Parse the first JSON object in the completion text."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        newline = stripped.find("\n")
        if newline != -1:
            stripped = stripped[newline + 1 :]
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object in completion")
    parsed = json.loads(stripped[start : end + 1])
    return as_mapping(parsed)


def parse_tailored_document(text: str) -> ResumeContent:
    """Strict parse: ``{"document": {...}}`` -> ``ResumeContent``."""
    payload = _extract_json_object(text)
    document = payload.get("document")
    if not isinstance(document, Mapping):
        raise ValueError("completion missing 'document' object")
    return ResumeContent.from_dict(as_mapping(document))


@dataclass(frozen=True, slots=True)
class _DraftAudit:
    """Audit fields for one ``resume_tailoring`` event."""

    prompt_sha256: str
    tokens_in: int
    tokens_out: int
    outcome: str
    error: str | None = None


class ResumeTailoringDrafter:
    """Drafts a tailored ``ResumeContent`` via ``LlmGateway`` under budget."""

    def __init__(
        self,
        llm: LlmGateway,
        events: ApplicationEventRepository,
        *,
        model: str,
        monthly_token_budget: int,
    ) -> None:
        self._llm = llm
        self._events = events
        self._model = model
        self._monthly_token_budget = monthly_token_budget

    def draft(
        self,
        *,
        application_id: ApplicationId,
        job: Job,
        base: ResumeContent,
        suggestions: TailoringSuggestions,
    ) -> tuple[ResumeContent, dict[str, object]] | None:
        """Return ``(tailored document, audit meta)`` or ``None`` on failure."""
        if self._monthly_token_budget <= 0 or self._budget_exhausted():
            self._record(
                application_id,
                _DraftAudit(
                    prompt_sha256="",
                    tokens_in=0,
                    tokens_out=0,
                    outcome="budget_exhausted",
                    error="monthly token budget exhausted",
                ),
            )
            return None
        system, user = build_resume_tailoring_prompt(job=job, base=base, suggestions=suggestions)
        prompt_sha256 = hashlib.sha256(user.encode("utf-8")).hexdigest()
        completion = self._complete(application_id, system, user, prompt_sha256)
        if completion is None:
            return None
        document = self._parse(application_id, completion, prompt_sha256)
        if document is None:
            return None
        self._record(
            application_id,
            _DraftAudit(
                prompt_sha256=prompt_sha256,
                tokens_in=completion.tokens_in,
                tokens_out=completion.tokens_out,
                outcome="drafted",
            ),
        )
        return document, {
            "model": self._model,
            "prompt_sha256": prompt_sha256,
            "tokens_in": completion.tokens_in,
            "tokens_out": completion.tokens_out,
        }

    def _complete(
        self,
        application_id: ApplicationId,
        system: str,
        user: str,
        prompt_sha256: str,
    ) -> LlmCompletion | None:
        try:
            return self._llm.complete(
                system=system,
                user=user,
                max_tokens=LLM_RESUME_MAX_COMPLETION_TOKENS,
            )
        except Exception as exc:  # drafting must never sink the request
            self._record(
                application_id,
                _DraftAudit(
                    prompt_sha256=prompt_sha256,
                    tokens_in=0,
                    tokens_out=0,
                    outcome="llm_error",
                    error=str(exc)[:LLM_EVENT_ERROR_MAX_LENGTH],
                ),
            )
            return None

    def _parse(
        self,
        application_id: ApplicationId,
        completion: LlmCompletion,
        prompt_sha256: str,
    ) -> ResumeContent | None:
        try:
            return parse_tailored_document(completion.text)
        except (ValueError, DomainValidationError, KeyError, TypeError) as exc:
            self._record(
                application_id,
                _DraftAudit(
                    prompt_sha256=prompt_sha256,
                    tokens_in=completion.tokens_in,
                    tokens_out=completion.tokens_out,
                    outcome="parse_failed",
                    error=str(exc)[:LLM_EVENT_ERROR_MAX_LENGTH],
                ),
            )
            return None

    def _budget_exhausted(self) -> bool:
        return self._events.llm_tokens_since(_month_start()) >= self._monthly_token_budget

    def _record(self, application_id: ApplicationId, audit: _DraftAudit) -> None:
        payload: dict[str, object] = {
            "target": "resume",
            "model": self._model,
            "prompt_sha256": audit.prompt_sha256,
            "tokens_in": audit.tokens_in,
            "tokens_out": audit.tokens_out,
            "outcome": audit.outcome,
        }
        if audit.error is not None:
            payload["error"] = audit.error
        self._events.add(
            ApplicationEventDraft(
                application_id=application_id,
                kind=ApplicationEventKind.RESUME_TAILORING,
                payload=payload,
            )
        )

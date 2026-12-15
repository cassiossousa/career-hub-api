"""LLM requirement extraction: opt-in post-ingest enrichment.

The deterministic section parser (``domain.requirement_extract``) runs on
every ingested job; this pass exists for descriptions whose requirement
sections the lexicon cannot see. It mirrors the other LLM surfaces —
failure-isolated (any error returns ``None`` so the heuristic output
stands), JSON-object responses, bounded output — but the token budget is
process-local: ingestion has no application to anchor an
``application_events`` audit row, so usage is counted in memory per
process. Operators enabling ``llm_requirement_extraction_enabled`` accept
that the monthly cap is per-process, not global.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime

from job_tracker_api.domain.job_documents import (
    JobPatch,
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import REQUIREMENTS_MAX_COUNT
from job_tracker_api.domain.jobs import Job, JobRepository
from job_tracker_api.domain.llm import LlmGateway
from job_tracker_api.domain.requirement_emphasis import EMPHASIS_PRESERVE_MIN_WEIGHT
from job_tracker_api.domain.requirement_extract import (
    MAX_ITEM_CHARS,
    NICE_SECTION_WEIGHT,
    REQUIRED_SECTION_WEIGHT,
    RequirementExtractor,
    _fold,
)
from job_tracker_api.domain.validation import (
    DomainValidationError,
    JobId,
    as_mapping,
    clean_text,
)

LLM_REQ_MAX_COMPLETION_TOKENS = 2_000
LLM_REQ_MAX_DESCRIPTION_CHARS = 8_000
LLM_REQ_MAX_ITEMS_PER_LIST = 15

# Post-ingest enrichment bounds: per-run call cap and the description
# floor below which the LLM is not worth a completion.
ENRICH_MAX_PER_RUN = 25
ENRICH_MIN_DESCRIPTION_CHARS = 400
ENRICH_MIN_HEURISTIC = 3
# (job_id, title, description, source_score) — score is ingest-time
# prioritization metadata only, never persisted (ADR 0015).
EnrichCandidate = tuple[JobId, str, str, float | None]

_SYSTEM_PROMPT = (
    "You extract hiring requirements from job postings. "
    "Respond with a single JSON object, no prose: "
    '{"required": ["..."], "preferred": ["..."]}. '
    '"required" holds must-have qualifications; "preferred" holds '
    "nice-to-have items. Each item is a short noun phrase in the "
    "posting's own language. Return empty lists when the posting has "
    "no discernible requirements. Never invent requirements."
)


def _month_start() -> datetime:
    now = datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _clean_item(item: object, weight: int) -> Requirement | None:
    if not isinstance(item, str):
        return None
    text = clean_text(item.strip(), field="requirement text", max_length=MAX_ITEM_CHARS)
    if not text:
        return None
    return Requirement(
        text=text,
        classification=RequirementClassification.UNPROVEN,
        weight=weight,
    )


def _clean_list(items: object, weight: int) -> list[Requirement]:
    if not isinstance(items, list):
        return []
    cleaned: list[Requirement] = []
    for item in items[:LLM_REQ_MAX_ITEMS_PER_LIST]:
        requirement = _clean_item(item, weight)
        if requirement is not None:
            cleaned.append(requirement)
    return cleaned


def _requirements_from_payload(payload: Mapping[str, object]) -> tuple[Requirement, ...]:
    requirements: list[Requirement] = []
    for key, weight in (
        ("required", REQUIRED_SECTION_WEIGHT),
        ("preferred", NICE_SECTION_WEIGHT),
    ):
        remaining = REQUIREMENTS_MAX_COUNT - len(requirements)
        requirements.extend(_clean_list(payload.get(key), weight)[:remaining])
        if len(requirements) >= REQUIREMENTS_MAX_COUNT:
            return tuple(requirements)
    return tuple(requirements)


def _parse_requirements(text: str) -> tuple[Requirement, ...] | None:
    """Strict-parse ``{"required": [...], "preferred": [...]}``."""
    stripped = text.strip()
    if stripped.startswith("```"):
        newline = stripped.find("\n")
        if newline != -1:
            stripped = stripped[newline + 1 :]
        stripped = stripped.strip("`").strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        payload = as_mapping(json.loads(stripped[start : end + 1]))
    except (ValueError, DomainValidationError):
        return None
    return _requirements_from_payload(payload)


class LlmRequirementExtractor:
    """``RequirementExtractor`` backed by ``LlmGateway`` under a token cap."""

    def __init__(
        self,
        llm: LlmGateway,
        *,
        model: str,
        monthly_token_budget: int,
    ) -> None:
        self._llm = llm
        self._model = model
        self._monthly_token_budget = monthly_token_budget
        self._month = _month_start()
        self._tokens = 0

    def extract(self, *, title: str, description: str) -> tuple[Requirement, ...] | None:
        """Return extracted requirements, or ``None`` to keep heuristics."""
        if self._monthly_token_budget <= 0 or self._budget_exhausted():
            return None
        user = (
            f"Job title: {title}\n\n"
            f"Job description:\n{description[:LLM_REQ_MAX_DESCRIPTION_CHARS]}"
        )
        try:
            completion = self._llm.complete(
                system=_SYSTEM_PROMPT,
                user=user,
                max_tokens=LLM_REQ_MAX_COMPLETION_TOKENS,
            )
        except Exception:
            return None
        self._tokens += completion.tokens_in + completion.tokens_out
        return _parse_requirements(completion.text)

    def _budget_exhausted(self) -> bool:
        now = _month_start()
        if now != self._month:
            self._month = now
            self._tokens = 0
        return self._tokens >= self._monthly_token_budget


def enrich_requirements(
    extractor: RequirementExtractor | None,
    jobs: JobRepository,
    candidates: list[EnrichCandidate],
) -> None:
    """LLM pass over jobs whose heuristic extraction found too little.

    Failure-isolated per job: extractor errors or empty results leave
    the heuristic-persisted requirements untouched.
    """
    if extractor is None:
        return
    # Native source scores (e.g. Empregos ES relevance) order the
    # bounded enrichment budget; unscored items keep fetch order.
    ordered = sorted(candidates, key=lambda c: (c[3] is None, -(c[3] or 0.0)))
    for candidate in ordered[:ENRICH_MAX_PER_RUN]:
        _enrich_one(extractor, jobs, candidate)


def _emphasis_preserved(job: Job | None) -> tuple[Requirement, ...]:
    """Emphasis-derived requirements survive LLM replacement — the posting
    itself flagged them, so the extractor cannot demote them."""
    requirements = job.requirements if job is not None else ()
    return tuple(r for r in requirements if r.weight >= EMPHASIS_PRESERVE_MIN_WEIGHT)


def _merge_enriched(
    preserved: tuple[Requirement, ...],
    extracted: tuple[Requirement, ...],
) -> tuple[Requirement, ...]:
    merged = list(preserved)
    seen = {_fold(req.text) for req in preserved}
    for requirement in extracted:
        key = _fold(requirement.text)
        if key in seen or len(merged) >= REQUIREMENTS_MAX_COUNT:
            continue
        seen.add(key)
        merged.append(requirement)
    return tuple(merged)


def _enrich_one(
    extractor: RequirementExtractor,
    jobs: JobRepository,
    candidate: EnrichCandidate,
) -> None:
    job_id, title, description, _score = candidate
    try:
        requirements = extractor.extract(title=title, description=description)
        if requirements:
            preserved = _emphasis_preserved(jobs.get(job_id))
            jobs.update(
                job_id,
                JobPatch(requirements=_merge_enriched(preserved, requirements)),
            )
    except Exception:
        return  # enrichment must never sink an ingestion run

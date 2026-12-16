"""Strict JSON payload parsing for LLM requirement extraction.

Split from ``requirement_extract_llm`` (module-length gate): turns the
model's ``{"required": [...], "preferred": [...], "key_terms": [...]}``
response into deduped ``Requirement`` objects. Pure functions; any
malformed payload yields ``None``/empty so the heuristic output stands.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from job_tracker_api.domain.job_documents import (
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.requirement_emphasis import KEY_TERM_WEIGHT
from job_tracker_api.domain.requirement_extract import (
    MAX_ITEM_CHARS,
    NICE_SECTION_WEIGHT,
    REQUIRED_SECTION_WEIGHT,
    _fold,
)
from job_tracker_api.domain.validation import (
    DomainValidationError,
    as_mapping,
    clean_text,
)

LLM_REQ_MAX_ITEMS_PER_LIST = 15

_PAYLOAD_LISTS: tuple[tuple[str, int], ...] = (
    ("required", REQUIRED_SECTION_WEIGHT),
    ("preferred", NICE_SECTION_WEIGHT),
    ("key_terms", KEY_TERM_WEIGHT),
)


def _clean_item(item: object, weight: int) -> Requirement | None:
    if not isinstance(item, str):
        return None
    # clean_text raises on empty/over-length input; _enrich_one isolates
    # the failure, so a malformed item drops the whole payload to heuristics.
    text = clean_text(item.strip(), field="requirement text", max_length=MAX_ITEM_CHARS)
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


def _extend_deduped(
    requirements: list[Requirement],
    seen: set[str],
    items: list[Requirement],
) -> None:
    """Append items whose folded text was not seen before."""
    for item in items:
        folded = _fold(item.text)
        if folded in seen:
            continue
        seen.add(folded)
        requirements.append(item)


def _dedupe_payload_items(payload: Mapping[str, object]) -> list[Requirement]:
    """Flatten the payload lists in priority order, dropping cross-list dupes.

    At most ``3 * LLM_REQ_MAX_ITEMS_PER_LIST`` items survive, well under
    ``REQUIREMENTS_MAX_COUNT``, so no cap check is needed here.
    """
    requirements: list[Requirement] = []
    seen: set[str] = set()
    for key, weight in _PAYLOAD_LISTS:
        _extend_deduped(requirements, seen, _clean_list(payload.get(key), weight))
    return requirements


def _requirements_from_payload(payload: Mapping[str, object]) -> tuple[Requirement, ...]:
    return tuple(_dedupe_payload_items(payload))


def _parse_requirements(text: str) -> tuple[Requirement, ...] | None:
    """Strict-parse ``{"required": [...], "preferred": [...], "key_terms": [...]}``."""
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

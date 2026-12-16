"""Emphasis-aware requirement extraction pipeline.

Composes the section primitives in ``requirement_extract`` with two extra
signals job boards encode in markup:

- markdown ``**bold**``/``__bold__`` spans left in plain-text descriptions
  (weight ``EMPHASIS_WEIGHT``), suppressed inside excluded sections;
- parser-recovered emphasis terms (HTML ``<strong>``/``<b>`` via
  ``IngestedJob.emphasized``) merged by ``merge_emphasis_terms``.

Emphasis outranks required-section items (7) but stays under the weight
cap — Jobscan/Gupy treat posting-highlighted terms as the strongest
keyword signal. Pure stdlib, no I/O, no clock.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import replace

from job_tracker_api.domain.job_documents import (
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import (
    EMPHASIS_TERM_MAX_LENGTH,
    REQUIREMENTS_MAX_COUNT,
)
from job_tracker_api.domain.matching_text import _content_tokens
from job_tracker_api.domain.requirement_extract import (
    _MD_MARKER_RE,
    _STRIP_CHARS,
    MAX_ITEM_CHARS,
    _fold,
    _heading_key,
    _looks_like_heading,
    _requirement_for_line,
    _section_kind,
)
from job_tracker_api.domain.validation import clean_text

# Emphasis marks terms the posting itself highlights — they outrank
# required-section items (7) but stay under the weight cap (10).
EMPHASIS_WEIGHT = 9
EMPHASIS_PRESERVE_MIN_WEIGHT = EMPHASIS_WEIGHT
# LLM-extracted key terms: semantically emphasized by the posting but
# below posting-explicit bold/required markers (9) — between required
# section items (7) and emphasis (9).
KEY_TERM_WEIGHT = 8
_EMPHASIS_MIN_CHARS = 2
_EMPHASIS_MAX_CHARS = EMPHASIS_TERM_MAX_LENGTH
_EMPHASIS_MAX_ITEMS = 10

_MD_EMPHASIS_RE = re.compile(r"(?<![\w*])\*\*([^*]+)\*\*(?![\w*])|(?<!\w)__([^_\n]+)__(?!\w)")


def _emphasis_text(raw: str) -> str:
    """Clean one emphasis span into candidate term text."""
    text = _MD_MARKER_RE.sub("", raw)
    return " ".join(text.split()).strip(_STRIP_CHARS + ":;")


def _emphasis_ok(text: str) -> bool:
    """Emphasis must be a content-bearing phrase, not a section heading."""
    if not (_EMPHASIS_MIN_CHARS <= len(text) <= _EMPHASIS_MAX_CHARS):
        return False
    if _section_kind(_heading_key(text)) is not None:
        return False
    return bool(_content_tokens(text))


def _emphasis_spans(line: str) -> list[str]:
    """Markdown ``**bold**``/``__bold__`` spans on one line, cleaned."""
    spans: list[str] = []
    for match in _MD_EMPHASIS_RE.finditer(line):
        text = _emphasis_text(match.group(1) or match.group(2) or "")
        if _emphasis_ok(text):
            spans.append(text)
    return spans


def _line_emphasis(line: str, section: str | None) -> list[str]:
    """Emphasis spans on a line; suppressed inside excluded sections."""
    if section == "excluded":
        return []
    return _emphasis_spans(line)


def _emphasis_requirement(text: str) -> Requirement:
    return Requirement(
        text=clean_text(text, field="requirement text", max_length=MAX_ITEM_CHARS),
        classification=RequirementClassification.UNPROVEN,
        weight=EMPHASIS_WEIGHT,
    )


def _promote_emphasis(requirements: list[Requirement], key: str) -> None:
    """Raise an existing requirement's weight when the posting bolded it."""
    for index, req in enumerate(requirements):
        if _fold(req.text) == key and req.weight < EMPHASIS_WEIGHT:
            requirements[index] = replace(req, weight=EMPHASIS_WEIGHT)
            return


def _append_one_emphasis(
    requirements: list[Requirement],
    seen: set[str],
    text: str,
    added: int,
) -> int:
    """Append one unseen emphasis requirement; returns the new ``added``."""
    if len(requirements) >= REQUIREMENTS_MAX_COUNT:
        return added
    seen.add(_fold(text))
    requirements.append(_emphasis_requirement(text))
    return added + 1


def _append_emphasis(
    requirements: list[Requirement],
    seen: set[str],
    texts: Iterable[str],
) -> None:
    """Merge emphasis terms: promote matching requirements to
    ``EMPHASIS_WEIGHT``, append unseen ones, deduped on folded text."""
    added = 0
    for raw in texts:
        text = _emphasis_text(raw)
        if not _emphasis_ok(text):
            continue
        key = _fold(text)
        if key in seen:
            _promote_emphasis(requirements, key)
            continue
        added = _append_one_emphasis(requirements, seen, text, added)
        if added >= _EMPHASIS_MAX_ITEMS:
            break


def merge_emphasis_terms(
    requirements: tuple[Requirement, ...],
    terms: Iterable[str],
) -> tuple[Requirement, ...]:
    """Merge parser-extracted emphasis terms (e.g. HTML ``<strong>``) into
    the requirement tuple at ``EMPHASIS_WEIGHT``, deduped on folded text."""
    merged = list(requirements)
    seen = {_fold(req.text) for req in merged}
    _append_emphasis(merged, seen, terms)
    return tuple(merged)


def extract_requirements(title: str, description: str) -> tuple[Requirement, ...]:
    """Extract requirement entries from a job title + description.

    Returns at most ``REQUIREMENTS_MAX_COUNT`` items. Items found under
    nice-to-have headings get a lower weight than required-section items;
    markdown-bolded spans get ``EMPHASIS_WEIGHT``. Emphasis inside
    excluded sections (benefits, legal) is ignored. Lines that look like
    headings close the current section; excluded headings suppress
    collection.
    """
    requirements: list[Requirement] = []
    emphasis: list[str] = []
    section: str | None = None
    per_section: dict[str, int] = {}
    for raw_line in description.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        emphasis.extend(_line_emphasis(line, section))
        key = _heading_key(line)
        kind = _section_kind(key)
        if kind is not None or _looks_like_heading(line, key):
            section = kind
            continue
        outcome = _requirement_for_line(line, section, per_section, len(requirements))
        if outcome is None:
            continue
        section_key, requirement = outcome
        requirements.append(requirement)
        per_section[section_key] = per_section.get(section_key, 0) + 1
    seen = {_fold(req.text) for req in requirements}
    _append_emphasis(requirements, seen, emphasis)
    return tuple(requirements)

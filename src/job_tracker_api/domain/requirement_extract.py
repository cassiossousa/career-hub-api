"""Deterministic requirement extraction from job description text.

Scraped postings arrive as one flat ``description`` blob; real ATS all
parse structured requirements first (see ``docs/ats-match-research.md``
C1). This module recovers the requirement *sections* a human reader sees —
"Requisitos", "Requirements", "O que você precisa", "Nice to have",
"Diferenciais" — and emits bounded ``Requirement`` tuples so the existing
weighted-coverage scoring in ``matching_engine`` works on ingested jobs.

Pure stdlib, no I/O, no clock. PT-BR + EN heading lexicon; classification
is always ``UNPROVEN`` (adherence is a user assessment, not derivable).

The emphasis-aware pipeline (markdown ``**bold**`` spans, ``EMPHASIS_WEIGHT``)
lives in ``requirement_emphasis``, which composes these section primitives.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import replace
from typing import Protocol

from job_tracker_api.domain.job_documents import (
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import (
    EMPHASIS_TERM_MAX_LENGTH,
    REQUIREMENTS_MAX_COUNT,
)
from job_tracker_api.domain.matching_text import _content_tokens
from job_tracker_api.domain.requirement_lexicon import (
    _EXCLUDED_HEADINGS,
    _NICE_HEADINGS,
    _REQUIRED_HEADINGS,
)
from job_tracker_api.domain.validation import clean_text

REQUIRED_SECTION_WEIGHT = 7
NICE_SECTION_WEIGHT = 3
_MAX_ITEMS_PER_SECTION = 20
MAX_ITEM_CHARS = 300
_MIN_ITEM_CHARS = 4
_HEADING_MAX_CHARS = 80

_BULLET_RE = re.compile(r"^\s*(?:[-*•·‐‑‒–—―]|\(?\d{1,2}[.)])\s+")  # noqa: RUF001
_MD_DECOR_RE = re.compile(r"^[#>*\s]+|[#*\s]+$")
_STRIP_CHARS = " \t-‐‑‒–—―•·"  # noqa: RUF001
_MD_MARKER_RE = re.compile(r"\*\*|__")
_TRAILING_COLON_RE = re.compile(r":+\s*$")


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def _heading_key(line: str) -> str:
    """Normalize a candidate heading line for lexicon lookup."""
    stripped = _MD_DECOR_RE.sub("", line.strip())
    stripped = _TRAILING_COLON_RE.sub("", stripped).strip()
    return _fold(stripped)


def _heading_key_valid(key: str) -> bool:
    return bool(key) and len(key) <= _HEADING_MAX_CHARS and "." not in key and ";" not in key


def _known_heading(key: str) -> bool:
    return key in _REQUIRED_HEADINGS or key in _NICE_HEADINGS or key in _EXCLUDED_HEADINGS


def _looks_like_heading(line: str, key: str) -> bool:
    """Short, unpunctuated, title-ish lines act as section boundaries."""
    if not _heading_key_valid(key):
        return False
    if _known_heading(key):
        return True
    words = key.split()
    return len(words) <= 6 and (line[:1].isupper() or line[:1] == "#")


def _section_kind(key: str) -> str | None:
    """``required`` / ``nice`` / ``excluded`` / None (non-heading)."""
    if key in _REQUIRED_HEADINGS:
        return "required"
    if key in _NICE_HEADINGS:
        return "nice"
    if key in _EXCLUDED_HEADINGS:
        return "excluded"
    return None


def _item_text(line: str) -> str:
    text = _BULLET_RE.sub("", line.strip())
    return _MD_MARKER_RE.sub("", text).strip(_STRIP_CHARS)


def _active_section(
    section: str | None,
    per_section: dict[str, int],
    total: int,
) -> str | None:
    """The section a line may contribute to, or None when collection stops."""
    if section is None or section == "excluded":
        return None
    count = per_section.get(section, 0)
    if count >= _MAX_ITEMS_PER_SECTION or total >= REQUIREMENTS_MAX_COUNT:
        return None
    return section


def _requirement_for_line(
    line: str,
    section: str | None,
    per_section: dict[str, int],
    total: int,
) -> tuple[str, Requirement] | None:
    """Build the requirement for a non-heading line, or None when skipped."""
    active = _active_section(section, per_section, total)
    if active is None:
        return None
    text = _item_text(line)
    if not (_MIN_ITEM_CHARS <= len(text) <= MAX_ITEM_CHARS):
        return None
    weight = REQUIRED_SECTION_WEIGHT if active == "required" else NICE_SECTION_WEIGHT
    return active, Requirement(
        text=clean_text(text, field="requirement text", max_length=MAX_ITEM_CHARS),
        classification=RequirementClassification.UNPROVEN,
        weight=weight,
    )


class RequirementExtractor(Protocol):
    """Optional enrichment port: returns requirements or ``None`` on failure.

    The deterministic ``extract_requirements`` is the always-on path;
    implementations (e.g. an LLM pass) must be failure-isolated and may
    return ``None`` to leave the heuristic result in place.
    """

    def extract(self, *, title: str, description: str) -> tuple[Requirement, ...] | None: ...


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

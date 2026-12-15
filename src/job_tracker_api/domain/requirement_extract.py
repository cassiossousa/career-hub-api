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
from typing import Protocol

from job_tracker_api.domain.job_documents import (
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import REQUIREMENTS_MAX_COUNT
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

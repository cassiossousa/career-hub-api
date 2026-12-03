"""Deterministic requirement extraction from job description text.

Scraped postings arrive as one flat ``description`` blob; real ATS all
parse structured requirements first (see ``docs/ats-match-research.md``
C1). This module recovers the requirement *sections* a human reader sees —
"Requisitos", "Requirements", "O que você precisa", "Nice to have",
"Diferenciais" — and emits bounded ``Requirement`` tuples so the existing
weighted-coverage scoring in ``matching_engine`` works on ingested jobs.

Pure stdlib, no I/O, no clock. PT-BR + EN heading lexicon; classification
is always ``UNPROVEN`` (adherence is a user assessment, not derivable).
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
from job_tracker_api.domain.validation import clean_text

# --- Heading lexicon ---------------------------------------------------------

_REQUIRED_HEADINGS = frozenset(
    {
        "requisitos",
        "requisitos e qualificacoes",
        "requisitos e qualificações",
        "qualificacoes",
        "qualificações",
        "requisitos tecnicos",
        "requisitos técnicos",
        "technical requirements",
        "requirements",
        "required qualifications",
        "what youll need",
        "what you will need",
        "what were looking for",
        "what we are looking for",
        "what youre looking for",
        "what you are looking for",
        "o que voce precisa",
        "o que você precisa",
        "o que buscamos",
        "perfil desejado",
        "about you",
        "skills",
        "competencias",
        "competências",
        "conhecimentos tecnicos",
        "conhecimentos técnicos",
        "experiencia necessaria",
        "experiência necessária",
    }
)

_NICE_HEADINGS = frozenset(
    {
        "desejavel",
        "desejável",
        "nice to have",
        "nice-to-have",
        "diferenciais",
        "bonus",
        "a mais",
        "plus",
        "será um diferencial",
        "sera um diferencial",
        "serao diferenciais",
        "preferred",
        "preferred qualifications",
        "desejaveis",
    }
)

# Legal / equal-opportunity boilerplate shared with the match-text
# boilerplate stripper (``matching_extract``) — one canonical list.
_LEGAL_HEADINGS = frozenset(
    {
        "equal opportunity",
        "equal opportunity employer",
        "oportunidade igual",
        "aviso legal",
        "legal",
        "politica de privacidade",
        "privacidade",
    }
)

_EXCLUDED_HEADINGS = _LEGAL_HEADINGS | frozenset(
    {
        "beneficios",
        "benefícios",
        "benefits",
        "benefits and perks",
        "sobre a empresa",
        "about us",
        "about the company",
        "quem somos",
        "como se candidatar",
        "como aplicar",
        "how to apply",
        "responsabilidades",
        "responsibilities",
        "atribuições",
        "atribuicoes",
        "o que voce fara",
        "o que você fará",
        "what youll do",
        "what you will do",
        "day to day",
        "sobre a vaga",
        "about the role",
        "the role",
        "nós",
        "we",
        "our",
        "a empresa",
        "the company",
    }
)

REQUIRED_SECTION_WEIGHT = 7
NICE_SECTION_WEIGHT = 3
_MAX_ITEMS_PER_SECTION = 20
MAX_ITEM_CHARS = 300
_MIN_ITEM_CHARS = 4
_HEADING_MAX_CHARS = 80

_BULLET_RE = re.compile(r"^\s*(?:[-*•·‐‑‒–—―]|\(?\d{1,2}[.)])\s+")  # noqa: RUF001
_MD_DECOR_RE = re.compile(r"^[#>*\s]+|[#*\s]+$")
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
    return _BULLET_RE.sub("", line.strip()).strip(" \t-‐‑‒–—―•·")  # noqa: RUF001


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


def extract_requirements(title: str, description: str) -> tuple[Requirement, ...]:
    """Extract requirement entries from a job title + description.

    Returns at most ``REQUIREMENTS_MAX_COUNT`` items. Items found under
    nice-to-have headings get a lower weight than required-section items.
    Lines that look like headings close the current section; excluded
    headings (benefits, about-us, responsibilities) suppress collection.
    """
    requirements: list[Requirement] = []
    section: str | None = None
    per_section: dict[str, int] = {}
    for raw_line in description.splitlines():
        line = raw_line.strip()
        if not line:
            continue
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
    return tuple(requirements)


class RequirementExtractor(Protocol):
    """Optional enrichment port: returns requirements or ``None`` on failure.

    The deterministic ``extract_requirements`` is the always-on path;
    implementations (e.g. an LLM pass) must be failure-isolated and may
    return ``None`` to leave the heuristic result in place.
    """

    def extract(self, *, title: str, description: str) -> tuple[Requirement, ...] | None: ...

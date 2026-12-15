"""Deterministic parsers: fetched payloads -> IngestedJob tuples.

Pure functions over strings/JSON — no I/O, no clock (``posted_at`` comes
from the source payload). HTML text extraction uses BeautifulSoup.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from datetime import UTC, datetime

from bs4 import BeautifulSoup

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.validation import TAG_MAX_LENGTH

_SLUG_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def slugify_tag(label: str) -> str:
    """Fold accents/case and reduce a label to a bounded slug tag."""
    slug = _SLUG_NON_ALNUM_RE.sub("-", _fold(label)).strip("-")
    return slug[:TAG_MAX_LENGTH].rstrip("-")


def html_to_text(html: str) -> str:
    """Strip HTML to plain text (collapses whitespace, keeps line breaks)."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    text = soup.get_text("\n")
    lines = (line.strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line)


_EMPHASIS_TAGS = ("strong", "b")
_EMPHASIS_MIN_CHARS = 2
_EMPHASIS_MAX_CHARS = 120
_EMPHASIS_MAX_TERMS = 20


def html_emphasis_terms(html: str) -> tuple[str, ...]:
    """Bolded (``<strong>``/``<b>``) phrases in document order.

    Job boards bold the terms they most want matched; ``html_to_text``
    flattens that signal away, so parsers capture it here and it becomes
    high-weight requirements at draft time. Dedupe is case-insensitive.
    """
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    seen: set[str] = set()
    terms: list[str] = []
    for tag in soup.find_all(_EMPHASIS_TAGS):
        text = " ".join(tag.get_text(" ").split())
        if not (_EMPHASIS_MIN_CHARS <= len(text) <= _EMPHASIS_MAX_CHARS):
            continue
        key = _fold(text)
        if key in seen:
            continue
        seen.add(key)
        terms.append(text)
        if len(terms) >= _EMPHASIS_MAX_TERMS:
            break
    return tuple(terms)


def _as_str(value: object) -> str:
    return value if isinstance(value, str) else ""


def normalize_mixed_separators(token: str) -> str | None:
    """Normalize a numeral containing both ``.`` and ``,`` separators.

    The rightmost separator is the decimal mark: ``6.878,65`` ->
    ``6878.65`` and ``6,878.65`` -> ``6878.65``. Returns ``None`` when
    the token does not contain both separators.
    """
    last_dot = token.rfind(".")
    last_comma = token.rfind(",")
    if last_dot == -1 or last_comma == -1:
        return None
    if last_comma > last_dot:
        return token.replace(".", "").replace(",", ".")
    return token.replace(",", "")


def _fold(text: str) -> str:
    """Lowercase and strip accents so 'Júnior'/'junior'/'ESTÁGIO' match."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def _int_from_str(value: str) -> int | None:
    try:
        return int(value)
    except ValueError:
        return None


def _coerce_number(value: object) -> int | None:
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if isinstance(value, str):
        return _int_from_str(value)
    return None


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    return _coerce_number(value)


def _parse_iso_datetime(value: object) -> datetime | None:
    """Parse an ISO-8601 timestamp; naive values are assumed UTC."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def dedupe_jobs(items: list[IngestedJob], seen: set[str], page_jobs: Iterable[IngestedJob]) -> None:
    """Append ``page_jobs`` to ``items`` skipping external_id/url repeats."""
    for item in page_jobs:
        key = item.external_id or item.url
        if key not in seen:
            seen.add(key)
            items.append(item)

"""Deterministic parsers: fetched payloads -> IngestedJob tuples.

Pure functions over strings/JSON — no I/O, no clock (``posted_at`` comes
from the source payload). HTML text extraction uses BeautifulSoup.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Iterable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from xml.etree.ElementTree import Element

from bs4 import BeautifulSoup
from defusedxml import ElementTree as ET

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.validation import TAG_MAX_LENGTH

REMOTEOK_API_URL = "https://remoteok.com/api"
WEWORKREMOTELY_PROGRAMMING_RSS = "https://weworkremotely.com/categories/remote-programming-jobs.rss"

_SLUG_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def slugify_tag(label: str) -> str:
    """Fold accents/case and reduce a label to a bounded slug tag."""
    slug = _SLUG_NON_ALNUM_RE.sub("-", _fold(label)).strip("-")
    return slug[:TAG_MAX_LENGTH].rstrip("-")


_CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}encoded"
_REGION_NS = "{http://weworkremotely.com/}region"


def html_to_text(html: str) -> str:
    """Strip HTML to plain text (collapses whitespace, keeps line breaks)."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    text = soup.get_text("\n")
    lines = (line.strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line)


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


def _epoch_to_dt(value: object) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(float(value), tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None


def parse_remoteok(payload: object) -> tuple[IngestedJob, ...]:
    """Parse the RemoteOK public JSON API into IngestedJob tuples.

    The API returns a JSON array whose first element is a legal/metadata
    notice (no ``id``); real postings carry ``id``, ``position``,
    ``company``, ``location``, ``url``, ``description`` (HTML), ``date``
    (epoch), and optional ``salary_min``/``salary_max``.
    """
    if not isinstance(payload, list):
        raise ValueError("remoteok payload is not a list")
    jobs: list[IngestedJob] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        job = _remoteok_job(item)
        if job is not None:
            jobs.append(job)
    return tuple(jobs)


def _remoteok_tags(raw_tags: object) -> tuple[str, ...]:
    if not isinstance(raw_tags, list):
        return ()
    return tuple(slug for slug in (slugify_tag(t) for t in raw_tags if isinstance(t, str)) if slug)


def _remoteok_url(url: str) -> str:
    return url if url.startswith("http") else f"https://remoteok.com{url}"


def _remoteok_location(item: dict[str, object]) -> str:
    return _as_str(item.get("location")) or "Remote"


def _remoteok_job(item: dict[str, object]) -> IngestedJob | None:
    job_id = item.get("id")
    position = _as_str(item.get("position"))
    company = _as_str(item.get("company"))
    url = _as_str(item.get("url"))
    if job_id is None or not position or not company or not url:
        return None
    return IngestedJob(
        url=_remoteok_url(url),
        title=position,
        company=company,
        location=_remoteok_location(item),
        external_id=f"remoteok-{job_id}",
        description=html_to_text(_as_str(item.get("description"))),
        remote=True,
        posted_at=_epoch_to_dt(item.get("date")),
        salary_min=_as_int(item.get("salary_min")),
        salary_max=_as_int(item.get("salary_max")),
        tags=_remoteok_tags(item.get("tags")),
    )


def parse_rfc822_date(value: str) -> datetime | None:
    """Parse an RFC 822/1123 date (RSS ``pubDate``) into aware UTC datetime."""
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _item_text(item: Element, tag: str) -> str:
    return (item.findtext(tag) or "").strip()


def parse_weworkremotely(rss_xml: str) -> tuple[IngestedJob, ...]:
    """Parse a WeWorkRemotely RSS feed into IngestedJob tuples.

    Item titles look like ``"Company: Role"``; ``link`` is the posting
    URL, ``pubDate`` the publish time, and ``content:encoded`` carries
    the HTML description.
    """
    try:
        root = ET.fromstring(rss_xml)
    except ET.ParseError as exc:
        raise ValueError(f"invalid RSS XML: {exc}") from exc
    jobs: list[IngestedJob] = []
    for item in root.iter("item"):
        job = _wwr_job(item)
        if job is not None:
            jobs.append(job)
    return tuple(jobs)


def _wwr_region(item: Element) -> str:
    return (
        _item_text(item, _REGION_NS) or _item_text(item, "region") or _item_text(item, "category")
    )


def _wwr_description(item: Element) -> str:
    return _item_text(item, _CONTENT_NS) or _item_text(item, "description")


def _wwr_location(item: Element) -> str:
    return _wwr_region(item) or "Remote"


def _wwr_job(item: Element) -> IngestedJob | None:
    title = _item_text(item, "title")
    link = _item_text(item, "link")
    if not title or not link:
        return None
    company, sep, role = title.partition(": ")
    if not sep or not company.strip():
        # ``IngestedJob.company`` is required; titles without the
        # "Company: Role" convention cannot be represented — skip them.
        return None
    return IngestedJob(
        url=link,
        title=role.strip(),
        company=company.strip(),
        location=_wwr_location(item),
        external_id=f"wwr-{hashlib.sha256(link.encode()).hexdigest()[:16]}",
        description=html_to_text(_wwr_description(item)),
        remote=True,
        posted_at=parse_rfc822_date(_item_text(item, "pubDate")),
    )


def dedupe_jobs(items: list[IngestedJob], seen: set[str], page_jobs: Iterable[IngestedJob]) -> None:
    """Append ``page_jobs`` to ``items`` skipping external_id/url repeats."""
    for item in page_jobs:
        key = item.external_id or item.url
        if key not in seen:
            seen.add(key)
            items.append(item)

"""WeWorkRemotely RSS parser -> IngestedJob tuples.

Item titles look like ``"Company: Role"``; ``link`` is the posting
URL, ``pubDate`` the publish time, and ``content:encoded`` carries
the HTML description.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from xml.etree.ElementTree import Element

from defusedxml import ElementTree as ET

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.infrastructure.ingestion_parsers import html_to_text

WEWORKREMOTELY_PROGRAMMING_RSS = "https://weworkremotely.com/categories/remote-programming-jobs.rss"
_CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}encoded"
_REGION_NS = "{http://weworkremotely.com/}region"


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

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
from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers import (
    html_emphasis_terms,
    html_to_text,
)
from job_tracker_api.infrastructure.ingestion_salary import (
    _salary_snippet,
    parse_salary_from_text,
)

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


def _wwr_salary(
    item: Element, description: str
) -> tuple[int | None, int | None, str | None, SalaryPeriod | None]:
    """``<salary>`` tag wins; else a currency-anchored description snippet.

    WWR quotes USD compensation annually unless the text says otherwise.
    """
    salary_tag = _item_text(item, "salary")
    text = salary_tag or _salary_snippet(description)
    if not text:
        return None, None, None, None
    parsed = parse_salary_from_text(
        text, default_currency="USD", default_period=SalaryPeriod.ANNUAL
    )
    if parsed[0] is None and parsed[1] is None:
        return None, None, None, None
    return parsed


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
    raw_description = _wwr_description(item)
    description = html_to_text(raw_description)
    salary_min, salary_max, currency, salary_period = _wwr_salary(item, description)
    return IngestedJob(
        url=link,
        title=role.strip(),
        company=company.strip(),
        location=_wwr_location(item),
        external_id=f"wwr-{hashlib.sha256(link.encode()).hexdigest()[:16]}",
        description=description,
        remote=True,
        posted_at=parse_rfc822_date(_item_text(item, "pubDate")),
        salary_min=salary_min,
        salary_max=salary_max,
        currency=currency,
        salary_period=salary_period,
        emphasized=html_emphasis_terms(raw_description),
    )

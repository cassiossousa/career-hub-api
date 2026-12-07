"""Parser for SerpApi ``google_jobs`` engine responses.

``GET https://serpapi.com/search.json?engine=google_jobs`` returns
``jobs_results`` — a list (or ``{"jobs": [...]}`` envelope) of postings
with ``title``, ``company_name``, ``location``, ``description``,
``apply_options`` (direct employer/ATS links), ``share_link`` (Google
redirect), ``job_id``, ``job_highlights`` (structured qualifications /
benefits / responsibilities), ``extensions`` and ``detected_extensions``
(``posted_at`` relative text, ``salary``, ``schedule_type``,
``work_from_home`` — see docs/ats-match-research.md Part A).
``serpapi_pagination.next_page_token`` drives paging (≤10 results/page).

Pure function — no I/O, no clock: ``now`` is injected by the fetcher so
relative ``posted_at`` strings resolve deterministically.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers import _as_str, slugify_tag
from job_tracker_api.infrastructure.ingestion_salary import parse_salary_from_text

SERPAPI_SEARCH_URL = "https://serpapi.com/search.json"
GOOGLE_JOBS_MAX_PAGES = 3

_POSTED_AGO_RE = re.compile(r"(\d+)\s+(minute|hour|day|week|month)s?\s+ago", re.IGNORECASE)
_AGO_DELTAS = {
    "minute": timedelta(minutes=1),
    "hour": timedelta(hours=1),
    "day": timedelta(days=1),
    "week": timedelta(weeks=1),
    "month": timedelta(days=30),
}


def _jobs_list(payload: dict[str, object]) -> object:
    results = payload.get("jobs_results")
    if isinstance(results, dict):
        return results.get("jobs")
    return results


def _apply_link(options: object) -> str:
    if not isinstance(options, list):
        return ""
    for option in options:
        if isinstance(option, dict):
            link = _as_str(option.get("link"))
            if link:
                return link
    return ""


def _job_url(job: dict[str, object]) -> str:
    """Prefer a direct apply link (stable, dedups with board sources)."""
    link = _apply_link(job.get("apply_options"))
    if link:
        return link
    for key in ("share_link", "link"):
        value = _as_str(job.get(key))
        if value:
            return value
    return ""


def _relative_posted_at(text: str, *, now: datetime) -> datetime | None:
    """``"4 days ago"`` -> aware datetime; unparseable -> None."""
    match = _POSTED_AGO_RE.search(text)
    if match is None:
        return None
    count = int(match.group(1))
    unit = match.group(2).lower()
    delta = _AGO_DELTAS.get(unit)
    if delta is None or count <= 0:
        return None
    return now - count * delta


def _detected_extensions(job: dict[str, object]) -> dict[str, object]:
    ext = job.get("detected_extensions")
    return ext if isinstance(ext, dict) else {}


def _highlight_block(entry: dict[str, object]) -> str:
    title = _as_str(entry.get("title"))
    items = entry.get("items")
    if not isinstance(items, list):
        return ""
    lines = [f"{title}:"] if title else []
    lines.extend(f"- {_as_str(item)}" for item in items if _as_str(item))
    if len(lines) <= (1 if title else 0):
        return ""
    return "\n".join(lines)


def _highlights_text(job: dict[str, object]) -> str:
    """``job_highlights`` ({title, items[]} entries) -> plain text block."""
    highlights = job.get("job_highlights")
    blocks: list[str] = []
    entries = highlights if isinstance(highlights, list) else []
    for entry in entries:
        if isinstance(entry, dict):
            block = _highlight_block(entry)
            if block:
                blocks.append(block)
    return "\n\n".join(blocks)


def _extensions_tags(job: dict[str, object]) -> tuple[str, ...]:
    tags: list[str] = []
    seen: set[str] = set()
    raw = job.get("extensions")
    if isinstance(raw, list):
        for item in raw:
            slug = slugify_tag(_as_str(item))
            if slug and slug not in seen:
                seen.add(slug)
                tags.append(slug)
    return tuple(tags)


def _google_company(job: dict[str, object]) -> str:
    return _as_str(job.get("company_name")) or "Unknown"


def _google_location(location: str) -> str:
    return location or "Worldwide"


def _google_external_id(job_id: str) -> str | None:
    return f"google:{job_id}" if job_id else None


def _google_remote(location: str, ext: dict[str, object]) -> bool:
    return "remote" in location.casefold() or ext.get("work_from_home") is True


def _google_salary(
    ext: dict[str, object], job: dict[str, object]
) -> tuple[int | None, int | None, str | None, SalaryPeriod | None]:
    salary_text = _as_str(ext.get("salary")) or _as_str(job.get("salary"))
    if not salary_text:
        return None, None, None, None
    return parse_salary_from_text(salary_text)


def _google_description(job: dict[str, object]) -> str:
    highlights = _highlights_text(job)
    return "\n\n".join(part for part in (_as_str(job.get("description")), highlights) if part)


def _google_job(job: dict[str, object], *, now: datetime) -> IngestedJob | None:
    title = _as_str(job.get("title"))
    url = _job_url(job)
    if not title or not url:
        return None
    location = _as_str(job.get("location"))
    ext = _detected_extensions(job)
    salary_min, salary_max, currency, salary_period = _google_salary(ext, job)
    return IngestedJob(
        url=url,
        title=title,
        company=_google_company(job),
        location=_google_location(location),
        external_id=_google_external_id(_as_str(job.get("job_id"))),
        description=_google_description(job),
        remote=_google_remote(location, ext),
        posted_at=_relative_posted_at(_as_str(ext.get("posted_at")), now=now),
        salary_min=salary_min,
        salary_max=salary_max,
        currency=currency,
        salary_period=salary_period,
        tags=_extensions_tags(job),
    )


def parse_google_jobs(payload: object, *, now: datetime) -> tuple[IngestedJob, ...]:
    """Parse one SerpApi google_jobs response into IngestedJob tuples."""
    if not isinstance(payload, dict):
        raise ValueError("google_jobs payload is not an object")
    jobs = _jobs_list(payload)
    if not isinstance(jobs, list):
        raise ValueError("google_jobs payload missing 'jobs_results' list")
    items: list[IngestedJob] = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        ingested = _google_job(job, now=now)
        if ingested is not None:
            items.append(ingested)
    return tuple(items)


def google_jobs_next_token(payload: object) -> str | None:
    """Return the SerpApi next-page token, or None when exhausted."""
    if not isinstance(payload, dict):
        return None
    pagination = payload.get("serpapi_pagination")
    if not isinstance(pagination, dict):
        return None
    token = pagination.get("next_page_token")
    return token if isinstance(token, str) and token else None


__all__ = [
    "GOOGLE_JOBS_MAX_PAGES",
    "SERPAPI_SEARCH_URL",
    "google_jobs_next_token",
    "parse_google_jobs",
]

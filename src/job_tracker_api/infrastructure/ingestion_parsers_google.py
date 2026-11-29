"""Parser for SerpApi ``google_jobs`` engine responses.

``GET https://serpapi.com/search.json?engine=google_jobs`` returns
``jobs_results`` — a list (or ``{"jobs": [...]}`` envelope) of postings
with ``title``, ``company_name``, ``location``, ``description``,
``apply_options`` (direct employer/ATS links), ``share_link`` (Google
redirect), ``job_id``, and ``detected_extensions`` (``posted_at`` is
relative text like "4 days ago" — not parseable, left unset).
``serpapi_pagination.next_page_token`` drives paging (≤10 results/page).
Pure function — no I/O.
"""

from __future__ import annotations

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.infrastructure.ingestion_parsers import _as_str

SERPAPI_SEARCH_URL = "https://serpapi.com/search.json"
GOOGLE_JOBS_MAX_PAGES = 3


def _jobs_list(payload: dict[str, object]) -> object:
    results = payload.get("jobs_results")
    if isinstance(results, dict):
        return results.get("jobs")
    return results


def _job_url(job: dict[str, object]) -> str:
    """Prefer a direct apply link (stable, dedups with board sources)."""
    options = job.get("apply_options")
    if isinstance(options, list):
        for option in options:
            if isinstance(option, dict):
                link = _as_str(option.get("link"))
                if link:
                    return link
    for key in ("share_link", "link"):
        value = _as_str(job.get(key))
        if value:
            return value
    return ""


def parse_google_jobs(payload: object) -> tuple[IngestedJob, ...]:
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
        title = _as_str(job.get("title"))
        url = _job_url(job)
        if not title or not url:
            continue
        location = _as_str(job.get("location"))
        job_id = _as_str(job.get("job_id"))
        items.append(
            IngestedJob(
                url=url,
                title=title,
                company=_as_str(job.get("company_name")) or "Unknown",
                location=location or "Worldwide",
                external_id=f"google:{job_id}" if job_id else None,
                description=_as_str(job.get("description")),
                remote="remote" in location.casefold(),
            )
        )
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

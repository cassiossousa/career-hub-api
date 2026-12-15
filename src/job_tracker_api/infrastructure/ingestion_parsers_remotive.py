"""Parser for the Remotive public remote-jobs JSON API.

``GET https://remotive.com/api/remote-jobs`` returns all current
postings (``total-job-count`` equals the returned ``jobs`` length — no
pagination), so it can join the ``JobSource.REMOTE`` full enumeration.
Free public API, no key. Pure function — no I/O.
"""

from __future__ import annotations

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers import (
    _as_str,
    _parse_iso_datetime,
    html_emphasis_terms,
    html_to_text,
    slugify_tag,
)
from job_tracker_api.infrastructure.ingestion_salary import parse_salary_from_text

REMOTIVE_API_URL = "https://remotive.com/api/remote-jobs"


def parse_remotive(payload: object) -> tuple[IngestedJob, ...]:
    """Parse the Remotive ``{"jobs": [...]}`` payload into IngestedJob tuples.

    Each job carries ``id``, ``url``, ``title``, ``company_name``,
    ``candidate_required_location``, ``description`` (HTML),
    ``publication_date`` (ISO-8601), ``category``, and ``tags``.
    """
    if not isinstance(payload, dict):
        raise ValueError("remotive payload is not an object")
    raw_jobs = payload.get("jobs")
    if not isinstance(raw_jobs, list):
        raise ValueError("remotive payload has no jobs list")
    jobs: list[IngestedJob] = []
    for item in raw_jobs:
        if not isinstance(item, dict):
            continue
        job = _remotive_job(item)
        if job is not None:
            jobs.append(job)
    return tuple(jobs)


def _remotive_tags(item: dict[str, object], category: str) -> tuple[str, ...]:
    raw_tags = item.get("tags")
    labels = [t for t in raw_tags if isinstance(t, str)] if isinstance(raw_tags, list) else []
    if category:
        labels.append(category)
    return tuple(slug for slug in (slugify_tag(t) for t in labels) if slug)


def _remotive_salary(salary: str) -> tuple[int | None, int | None, str | None, SalaryPeriod | None]:
    """Parse the free-text ``salary`` field; ``(None, ...)`` when absent."""
    if not salary:
        return None, None, None, None
    parsed = parse_salary_from_text(salary, default_period=SalaryPeriod.ANNUAL)
    if parsed[0] is None and parsed[1] is None:
        return None, None, None, None
    return parsed


def _remotive_job(item: dict[str, object]) -> IngestedJob | None:
    job_id = item.get("id")
    title = _as_str(item.get("title"))
    company = _as_str(item.get("company_name"))
    url = _as_str(item.get("url"))
    if job_id is None or not title or not company or not url:
        return None
    category = _as_str(item.get("category"))
    salary_min, salary_max, currency, salary_period = _remotive_salary(_as_str(item.get("salary")))
    return IngestedJob(
        url=url,
        title=title,
        company=company,
        location=_as_str(item.get("candidate_required_location")) or "Remote",
        external_id=f"remotive-{job_id}",
        description=html_to_text(_as_str(item.get("description"))),
        remote=True,
        posted_at=_parse_iso_datetime(item.get("publication_date")),
        salary_min=salary_min,
        salary_max=salary_max,
        currency=currency,
        salary_period=salary_period,
        tags=_remotive_tags(item, category),
        emphasized=html_emphasis_terms(_as_str(item.get("description"))),
    )

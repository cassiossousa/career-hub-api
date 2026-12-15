"""RemoteOK public API parser -> IngestedJob tuples.

The API returns a JSON array whose first element is a legal/metadata
notice (no ``id``); real postings carry ``id``, ``position``,
``company``, ``location``, ``url``, ``description`` (HTML), ``date``
(epoch), and optional ``salary_min``/``salary_max``.
"""

from __future__ import annotations

from datetime import UTC, datetime

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers import (
    _as_int,
    _as_str,
    html_emphasis_terms,
    html_to_text,
    slugify_tag,
)

REMOTEOK_API_URL = "https://remoteok.com/api"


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


def _remoteok_salary(
    item: dict[str, object],
) -> tuple[int | None, int | None, str | None, SalaryPeriod | None]:
    """RemoteOK quotes USD yearly compensation when a range is disclosed."""
    salary_min = _as_int(item.get("salary_min"))
    salary_max = _as_int(item.get("salary_max"))
    disclosed = salary_min is not None
    return (
        salary_min,
        salary_max,
        "USD" if disclosed else None,
        SalaryPeriod.ANNUAL if disclosed else None,
    )


def _remoteok_job(item: dict[str, object]) -> IngestedJob | None:
    job_id = item.get("id")
    position = _as_str(item.get("position"))
    company = _as_str(item.get("company"))
    url = _as_str(item.get("url"))
    if job_id is None or not position or not company or not url:
        return None
    salary_min, salary_max, currency, salary_period = _remoteok_salary(item)
    return IngestedJob(
        url=_remoteok_url(url),
        title=position,
        company=company,
        location=_remoteok_location(item),
        external_id=f"remoteok-{job_id}",
        description=html_to_text(_as_str(item.get("description"))),
        remote=True,
        posted_at=_epoch_to_dt(item.get("date")),
        salary_min=salary_min,
        salary_max=salary_max,
        currency=currency,
        salary_period=salary_period,
        tags=_remoteok_tags(item.get("tags")),
        emphasized=html_emphasis_terms(_as_str(item.get("description"))),
    )

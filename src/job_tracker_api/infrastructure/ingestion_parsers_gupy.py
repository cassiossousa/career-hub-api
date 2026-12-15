"""Parser for the Gupy public job-portal search API.

``GET https://portal.gupy.io/api/job-search/jobs`` aggregates every
employer hosted on Gupy — no key, no login — and returns ``data`` items
newest-first plus a ``pagination`` block. Each item carries ``id``,
``name``, ``careerPageName``, ``city``/``state``, ``workplaceType``,
``type`` (vacancy kind), ``publishedDate`` (ISO), ``jobUrl``, and an
HTML-ish ``description``. Pure function — no I/O.
"""

from __future__ import annotations

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobLevel, SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers import (
    _as_int,
    _as_str,
    _parse_iso_datetime,
    html_emphasis_terms,
    html_to_text,
)
from job_tracker_api.infrastructure.ingestion_salary import (
    _salary_snippet,
    parse_salary_from_text,
)

GUPY_SEARCH_URL = "https://portal.gupy.io/api/job-search/jobs"
GUPY_PAGE_SIZE = 100
# Newest-first ordering means a bounded page window covers fresh postings;
# the portal lists ~80k jobs, so a full crawl is neither polite nor useful.
GUPY_MAX_PAGES = 10


def _location(city: str, state: str) -> str:
    if city and state and city != state:
        return f"{city}, {state}"
    return city or state


def _level(vacancy_type: str) -> JobLevel | None:
    return JobLevel.INTERN if "internship" in vacancy_type.casefold() else None


def parse_gupy_jobs(payload: object) -> tuple[IngestedJob, ...]:
    """Parse one Gupy portal page into IngestedJob tuples."""
    if not isinstance(payload, dict):
        raise ValueError("gupy payload is not an object")
    data = payload.get("data")
    if not isinstance(data, list):
        raise ValueError("gupy payload missing 'data' list")
    items: list[IngestedJob] = []
    for job in data:
        if not isinstance(job, dict):
            continue
        ingested = _gupy_job(job)
        if ingested is not None:
            items.append(ingested)
    return tuple(items)


def _gupy_location(job: dict[str, object], remote: bool) -> str:
    location = _location(_as_str(job.get("city")), _as_str(job.get("state")))
    return location or ("Remote" if remote else "Brazil")


def _gupy_tags(job: dict[str, object]) -> tuple[str, ...]:
    return ("pcd",) if job.get("disabilities") in (True, "true", "1") else ()


def _gupy_range_dict(
    value: dict[str, object],
) -> tuple[int | None, int | None, str, SalaryPeriod] | None:
    """``salary``/``salaryRange`` object -> BRL monthly bounds, or ``None``."""
    salary_min = _as_int(value.get("min") or value.get("minimum"))
    salary_max = _as_int(value.get("max") or value.get("maximum"))
    if salary_min is None and salary_max is None:
        return None
    return salary_min, salary_max, "BRL", SalaryPeriod.MONTHLY


def _gupy_range_text(
    value: str,
) -> tuple[int | None, int | None, str | None, SalaryPeriod | None] | None:
    """Salary string field parsed with BRL/monthly defaults."""
    salary_min, salary_max, currency, period = parse_salary_from_text(
        value, default_currency="BRL", default_period=SalaryPeriod.MONTHLY
    )
    if salary_min is None:
        return None
    return salary_min, salary_max, currency or "BRL", period or SalaryPeriod.MONTHLY


def _gupy_salary_value(
    value: object,
) -> tuple[int | None, int | None, str | None, SalaryPeriod | None] | None:
    if isinstance(value, dict):
        return _gupy_range_dict(value)
    if isinstance(value, str) and value.strip():
        return _gupy_range_text(value)
    return None


def _gupy_structured_salary(
    job: dict[str, object],
) -> tuple[int | None, int | None, str | None, SalaryPeriod | None] | None:
    """Structured ``salary``/``salaryRange`` fields win over description text."""
    for key in ("salary", "salaryRange"):
        parsed = _gupy_salary_value(job.get(key))
        if parsed is not None:
            return parsed
    return None


def _gupy_salary(
    job: dict[str, object], description: str
) -> tuple[int | None, int | None, str | None, SalaryPeriod | None]:
    """Structured ``salary``/``salaryRange`` fields win; else description text.

    Gupy quotes CLT compensation monthly, so an unstated cadence on a BRL
    amount defaults to ``monthly``.
    """
    structured = _gupy_structured_salary(job)
    if structured is not None:
        return structured
    parsed = parse_salary_from_text(
        _salary_snippet(description), default_currency="BRL", default_period=SalaryPeriod.MONTHLY
    )
    if parsed[0] is None and parsed[1] is None:
        return None, None, None, None
    return parsed


def _gupy_job(job: dict[str, object]) -> IngestedJob | None:
    job_id = job.get("id")
    title = _as_str(job.get("name"))
    url = _as_str(job.get("jobUrl"))
    if job_id is None or not title or not url:
        return None
    workplace = _as_str(job.get("workplaceType"))
    remote = workplace.casefold() == "remote"
    vacancy_type = _as_str(job.get("type"))
    raw_description = _as_str(job.get("description"))
    description = html_to_text(raw_description)
    salary_min, salary_max, currency, salary_period = _gupy_salary(job, description)
    return IngestedJob(
        url=url,
        title=title,
        # Confidential postings carry no employer name on the portal.
        company=_as_str(job.get("careerPageName")) or "Confidencial",
        location=_gupy_location(job, remote),
        external_id=f"gupy:{job_id}",
        description=description,
        remote=remote,
        posted_at=_parse_iso_datetime(job.get("publishedDate")),
        level=_level(vacancy_type),
        salary_min=salary_min,
        salary_max=salary_max,
        currency=currency,
        salary_period=salary_period,
        tags=_gupy_tags(job),
        emphasized=html_emphasis_terms(raw_description),
    )

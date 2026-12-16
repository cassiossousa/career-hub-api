"""Parser for the Lever public postings JSON API.

The endpoint returns the company's full posting list in one response —
no pagination. Lever ships ``descriptionPlain`` ready to store plus
structured ``lists`` sections. See
``.agents/context/0036-board-fetchers-ranking-dedup.md``.
"""

from __future__ import annotations

from datetime import UTC, datetime

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers import (
    html_emphasis_terms,
    html_to_text,
)
from job_tracker_api.infrastructure.ingestion_parsers_boards import (
    _as_dict,
    _as_str,
    _location_or_remote,
    _remote_flag,
    board_display_name,
)

LEVER_BOARD_URL = "https://api.lever.co/v0/postings/{company}?mode=json"


def _parse_epoch_ms(value: object) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(float(value) / 1000, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None


def _lever_description(posting: dict[str, object]) -> str:
    """Plain body + structured ``lists`` sections + ``additionalPlain``."""
    parts = [_as_str(posting.get("descriptionPlain"))]
    lists = posting.get("lists")
    if isinstance(lists, list):
        for section in lists:
            if not isinstance(section, dict):
                continue
            heading = _as_str(section.get("text"))
            body = html_to_text(_as_str(section.get("content")))
            parts.append(f"{heading}\n{body}" if heading else body)
    parts.append(_as_str(posting.get("additionalPlain")))
    return "\n\n".join(part for part in parts if part)


def _lever_emphasis(posting: dict[str, object]) -> tuple[str, ...]:
    """Bolded phrases inside structured ``lists`` section HTML."""
    terms: list[str] = []
    lists = posting.get("lists")
    if isinstance(lists, list):
        for section in lists:
            if isinstance(section, dict):
                terms.extend(html_emphasis_terms(_as_str(section.get("content"))))
    return tuple(terms)


def _salary_bound(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def _lever_salary(
    posting: dict[str, object],
) -> tuple[int | None, int | None, str | None, SalaryPeriod | None]:
    """``salaryRange`` -> (min, max, currency, period); Lever ranges are annual."""
    salary = posting.get("salaryRange")
    if not isinstance(salary, dict):
        return None, None, None, None
    currency = _as_str(salary.get("currency"))
    if len(currency) != 3 or not currency.isalpha():
        currency = ""
    return (
        _salary_bound(salary.get("min")),
        _salary_bound(salary.get("max")),
        currency or None,
        SalaryPeriod.ANNUAL,
    )


def _lever_job(posting: dict[str, object], *, company: str, display: str) -> IngestedJob | None:
    job_id = posting.get("id")
    title = _as_str(posting.get("text"))
    url = _as_str(posting.get("hostedUrl"))
    if job_id is None or not title or not url:
        return None
    categories = _as_dict(posting.get("categories"))
    location_name = _as_str(categories.get("location"))
    workplace = _as_str(categories.get("workplaceType"))
    remote = workplace.casefold() == "remote" or _remote_flag(location_name, title)
    salary_min, salary_max, currency, salary_period = _lever_salary(posting)
    return IngestedJob(
        url=url,
        title=title,
        company=display,
        location=_location_or_remote(location_name, remote),
        external_id=f"{company}:{job_id}",
        description=_lever_description(posting),
        remote=remote,
        posted_at=_parse_epoch_ms(posting.get("createdAt")),
        salary_min=salary_min,
        salary_max=salary_max,
        currency=currency,
        salary_period=salary_period,
        contract_type=_as_str(categories.get("commitment")) or None,
        emphasized=_lever_emphasis(posting),
    )


def parse_lever_board(payload: object, *, company: str) -> tuple[IngestedJob, ...]:
    """Parse one Lever postings response into IngestedJob tuples."""
    if not isinstance(payload, list):
        raise ValueError("lever payload is not a list")
    display = board_display_name(company)
    items: list[IngestedJob] = []
    for posting in payload:
        if not isinstance(posting, dict):
            continue
        job = _lever_job(posting, company=company, display=display)
        if job is not None:
            items.append(job)
    return tuple(items)

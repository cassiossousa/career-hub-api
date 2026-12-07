"""Parsers for Greenhouse and Lever public job-board JSON APIs.

Both endpoints return the board's full posting list in one response —
no pagination. Greenhouse ships HTML ``content`` (sometimes entity-
encoded); Lever ships ``descriptionPlain`` ready to store. See
``.agents/context/0036-board-fetchers-ranking-dedup.md``.
"""

from __future__ import annotations

import html
import re
from datetime import UTC, datetime

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers import (
    html_to_text,
    slugify_tag,
)
from job_tracker_api.infrastructure.ingestion_salary import (
    _salary_period,
    _salary_snippet,
    parse_salary_from_text,
)

GREENHOUSE_BOARD_URL = (
    "https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true&pay_transparency=true"
)
LEVER_BOARD_URL = "https://api.lever.co/v0/postings/{company}?mode=json"

_WS = re.compile(r"\s+")


def board_display_name(token: str) -> str:
    """Derive a company label from a board slug ('acme-corp' -> 'Acme Corp')."""
    return _WS.sub(" ", token.replace("-", " ").replace("_", " ")).strip().title()


def _as_str(value: object) -> str:
    return value if isinstance(value, str) else ""


def _as_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _parse_iso_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _parse_epoch_ms(value: object) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(float(value) / 1000, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None


def _remote_flag(*texts: str) -> bool:
    return any("remote" in text.casefold() for text in texts if text)


def _named_tag_slugs(items: object) -> tuple[str, ...]:
    """``[{"name": ...}]`` board objects -> slug tags, deduped in order."""
    if not isinstance(items, list):
        return ()
    slugs = (slugify_tag(_as_str(entry.get("name"))) for entry in items if isinstance(entry, dict))
    return tuple(dict.fromkeys(slug for slug in slugs if slug))


def _location_or_remote(location_name: str, remote: bool) -> str:
    return location_name or ("Remote" if remote else "Worldwide")


def _greenhouse_posted_at(posting: dict[str, object]) -> datetime | None:
    return _parse_iso_datetime(posting.get("first_published")) or _parse_iso_datetime(
        posting.get("updated_at")
    )


def _pay_cents(value: object) -> int | None:
    """Cents payload -> major units; ``None`` for non-numeric/bool values."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value) // 100


def _pay_range_entry(
    entry: object,
) -> tuple[int | None, int | None, str | None, str | None]:
    """One ``pay_input_ranges`` entry -> ``(min, max, currency, title)``."""
    if not isinstance(entry, dict):
        return None, None, None, None
    currency = entry.get("currency_type")
    title = entry.get("title")
    return (
        _pay_cents(entry.get("min_cents")),
        _pay_cents(entry.get("max_cents")),
        currency.upper() if isinstance(currency, str) and len(currency) == 3 else None,
        title if isinstance(title, str) else None,
    )


def _pay_bounds(
    entries: list[tuple[int | None, int | None, str | None, str | None]],
) -> tuple[int | None, int | None]:
    """Lowest disclosed min and highest disclosed max across entries."""
    lows = [low for low, _, _, _ in entries if low is not None]
    highs = [high for _, high, _, _ in entries if high is not None]
    return (min(lows) if lows else None, max(highs) if highs else None)


def _pay_meta(
    entries: list[tuple[int | None, int | None, str | None, str | None]],
) -> tuple[str | None, SalaryPeriod]:
    """First currency code and period inferred from range titles."""
    currencies = [c for _, _, c, _ in entries if c is not None]
    titles = [t for _, _, _, t in entries if t]
    period = _salary_period(" ".join(titles)) or SalaryPeriod.ANNUAL
    return (currencies[0] if currencies else None, period)


def _pay_input_ranges(
    posting: dict[str, object],
) -> tuple[int | None, int | None, str | None, SalaryPeriod | None] | None:
    """Greenhouse ``pay_input_ranges`` cents -> (min, max, currency, period).

    Only published when the board opts into pay transparency; ranges are
    annualized for US employers, so an unstated cadence defaults to
    ``annual``. ``None`` when the posting carries no usable ranges.
    """
    ranges = posting.get("pay_input_ranges")
    if not isinstance(ranges, list):
        return None
    entries = [_pay_range_entry(entry) for entry in ranges]
    low, high = _pay_bounds(entries)
    if low is None and high is None:
        return None
    currency, period = _pay_meta(entries)
    return low, high, currency, period


def _greenhouse_pay_ranges(
    posting: dict[str, object], content: str
) -> tuple[int | None, int | None, str | None, SalaryPeriod | None]:
    """Structured pay ranges win; else salary text inside the posting content."""
    structured = _pay_input_ranges(posting)
    if structured is not None:
        return structured
    snippet = _salary_snippet(content)
    if not snippet:
        return None, None, None, None
    parsed = parse_salary_from_text(snippet, default_period=SalaryPeriod.ANNUAL)
    if parsed[0] is None and parsed[1] is None:
        return None, None, None, None
    return parsed


def _greenhouse_job(
    posting: dict[str, object], *, board: str, fallback_company: str
) -> IngestedJob | None:
    job_id = posting.get("id")
    title = _as_str(posting.get("title"))
    url = _as_str(posting.get("absolute_url"))
    if job_id is None or not title or not url:
        return None
    location = _as_dict(posting.get("location"))
    location_name = _as_str(location.get("name"))
    content = html.unescape(_as_str(posting.get("content")))
    salary_min, salary_max, currency, salary_period = _greenhouse_pay_ranges(posting, content)
    return IngestedJob(
        url=url,
        title=title,
        company=_as_str(posting.get("company_name")) or fallback_company,
        location=_location_or_remote(location_name, _remote_flag(title)),
        external_id=f"{board}:{job_id}",
        description=html_to_text(content),
        remote=_remote_flag(location_name, title),
        posted_at=_greenhouse_posted_at(posting),
        salary_min=salary_min,
        salary_max=salary_max,
        currency=currency,
        salary_period=salary_period,
        tags=_named_tag_slugs(posting.get("departments"))
        + _named_tag_slugs(posting.get("offices")),
    )


def parse_greenhouse_board(payload: object, *, board: str) -> tuple[IngestedJob, ...]:
    """Parse one Greenhouse board response into IngestedJob tuples."""
    if not isinstance(payload, dict):
        raise ValueError("greenhouse payload is not an object")
    jobs = payload.get("jobs")
    if not isinstance(jobs, list):
        raise ValueError("greenhouse payload missing 'jobs' list")
    fallback_company = board_display_name(board)
    items: list[IngestedJob] = []
    for posting in jobs:
        if not isinstance(posting, dict):
            continue
        job = _greenhouse_job(posting, board=board, fallback_company=fallback_company)
        if job is not None:
            items.append(job)
    return tuple(items)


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

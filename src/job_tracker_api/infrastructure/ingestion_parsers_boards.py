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
from job_tracker_api.infrastructure.ingestion_parsers import (
    html_to_text,
    slugify_tag,
)

GREENHOUSE_BOARD_URL = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"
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


def _named_tags(items: object) -> tuple[str, ...]:
    """``[{"name": ...}]`` board objects -> deduped slug tags."""
    tags: list[str] = []
    seen: set[str] = set()
    if isinstance(items, list):
        for entry in items:
            if isinstance(entry, dict):
                slug = slugify_tag(_as_str(entry.get("name")))
                if slug and slug not in seen:
                    seen.add(slug)
                    tags.append(slug)
    return tuple(tags)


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
        job_id = posting.get("id")
        title = _as_str(posting.get("title"))
        url = _as_str(posting.get("absolute_url"))
        if job_id is None or not title or not url:
            continue
        location = _as_dict(posting.get("location"))
        location_name = _as_str(location.get("name"))
        content = html.unescape(_as_str(posting.get("content")))
        company = _as_str(posting.get("company_name")) or fallback_company
        items.append(
            IngestedJob(
                url=url,
                title=title,
                company=company,
                location=location_name or ("Remote" if _remote_flag(title) else "Worldwide"),
                external_id=f"{board}:{job_id}",
                description=html_to_text(content),
                remote=_remote_flag(location_name, title),
                posted_at=_parse_iso_datetime(posting.get("first_published"))
                or _parse_iso_datetime(posting.get("updated_at")),
                tags=_named_tags(posting.get("departments")) + _named_tags(posting.get("offices")),
            )
        )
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


def _lever_salary(posting: dict[str, object]) -> tuple[int | None, int | None, str | None]:
    """``salaryRange`` -> (min, max, currency); absent/invalid -> (None, None, None)."""
    salary = posting.get("salaryRange")
    if not isinstance(salary, dict):
        return None, None, None
    currency = _as_str(salary.get("currency"))
    if len(currency) != 3 or not currency.isalpha():
        currency = ""
    low = salary.get("min")
    high = salary.get("max")
    min_value = int(low) if isinstance(low, (int, float)) and not isinstance(low, bool) else None
    max_value = int(high) if isinstance(high, (int, float)) and not isinstance(high, bool) else None
    return min_value, max_value, currency or None


def parse_lever_board(payload: object, *, company: str) -> tuple[IngestedJob, ...]:
    """Parse one Lever postings response into IngestedJob tuples."""
    if not isinstance(payload, list):
        raise ValueError("lever payload is not a list")
    display = board_display_name(company)
    items: list[IngestedJob] = []
    for posting in payload:
        if not isinstance(posting, dict):
            continue
        job_id = posting.get("id")
        title = _as_str(posting.get("text"))
        url = _as_str(posting.get("hostedUrl"))
        if job_id is None or not title or not url:
            continue
        categories = _as_dict(posting.get("categories"))
        location_name = _as_str(categories.get("location"))
        workplace = _as_str(categories.get("workplaceType"))
        remote = workplace.casefold() == "remote" or _remote_flag(location_name, title)
        salary_min, salary_max, currency = _lever_salary(posting)
        items.append(
            IngestedJob(
                url=url,
                title=title,
                company=display,
                location=location_name or ("Remote" if remote else "Worldwide"),
                external_id=f"{company}:{job_id}",
                description=_lever_description(posting),
                remote=remote,
                posted_at=_parse_epoch_ms(posting.get("createdAt")),
                salary_min=salary_min,
                salary_max=salary_max,
                currency=currency,
                contract_type=_as_str(categories.get("commitment")) or None,
            )
        )
    return tuple(items)

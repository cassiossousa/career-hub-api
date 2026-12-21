"""Parser for the Ashby public job-board JSON API.

The endpoint returns the org's full posting list in one response — no
pagination — with ``descriptionPlain``/``descriptionHtml`` inline, so no
detail calls are needed. See
``.agents/context/0036-board-fetchers-ranking-dedup.md``.
"""

from __future__ import annotations

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.infrastructure.ingestion_parsers import (
    html_emphasis_terms,
    html_to_text,
    slugify_tag,
)
from job_tracker_api.infrastructure.ingestion_parsers_boards import (
    _as_str,
    _location_or_remote,
    _parse_iso_datetime,
    _remote_flag,
    board_display_name,
)

ASHBY_BOARD_URL = "https://api.ashbyhq.com/posting-api/job-board/{org}"


def _as_bool(value: object) -> bool:
    return value is True


def _ashby_remote(posting: dict[str, object], location: str, title: str) -> bool:
    """``workplaceType == "remote"`` wins; bare ``isRemote`` counts only
    when no workplace type is stated (Ashby sets it on hybrid roles too)."""
    workplace = _as_str(posting.get("workplaceType")).casefold()
    if workplace == "remote":
        return True
    if workplace:
        return _remote_flag(location, title)
    return _as_bool(posting.get("isRemote")) or _remote_flag(location, title)


def _ashby_description(posting: dict[str, object]) -> str:
    plain = _as_str(posting.get("descriptionPlain"))
    if plain:
        return plain
    return html_to_text(_as_str(posting.get("descriptionHtml")))


def _ashby_tags(posting: dict[str, object]) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            slug
            for slug in (
                slugify_tag(_as_str(posting.get("department"))),
                slugify_tag(_as_str(posting.get("team"))),
            )
            if slug
        )
    )


def _ashby_job(posting: dict[str, object], *, org: str, display: str) -> IngestedJob | None:
    job_id = posting.get("id")
    title = _as_str(posting.get("title"))
    url = _as_str(posting.get("jobUrl"))
    if not isinstance(job_id, str) or not job_id or not title or not url:
        return None
    location = _as_str(posting.get("location"))
    remote = _ashby_remote(posting, location, title)
    return IngestedJob(
        url=url,
        title=title,
        company=display,
        location=_location_or_remote(location, remote),
        external_id=f"{org}:{job_id}",
        description=_ashby_description(posting),
        remote=remote,
        posted_at=_parse_iso_datetime(posting.get("publishedAt")),
        contract_type=_as_str(posting.get("employmentType")) or None,
        tags=_ashby_tags(posting),
        emphasized=html_emphasis_terms(_as_str(posting.get("descriptionHtml"))),
    )


def parse_ashby_board(payload: object, *, org: str) -> tuple[IngestedJob, ...]:
    """Parse one Ashby job-board response into IngestedJob tuples."""
    if not isinstance(payload, dict):
        raise ValueError("ashby payload is not an object")
    jobs = payload.get("jobs")
    if not isinstance(jobs, list):
        raise ValueError("ashby payload missing 'jobs' list")
    display = board_display_name(org)
    items: list[IngestedJob] = []
    for posting in jobs:
        if not isinstance(posting, dict):
            continue
        job = _ashby_job(posting, org=org, display=display)
        if job is not None:
            items.append(job)
    return tuple(items)

"""Parser for the Empregos.com.br public search API payloads.

``POST https://gatewayb2c.empregos.com.br/searchjob/v2/elastic/search``
returns ``jobPostingCollection`` items with ``referenceId``, ``title``,
``company.name``, ``location[]``, ``workplaceTypes``, ``role``,
``description`` (HTML), ``createdAt`` (ISO), and ``salary``. Pure
function — no I/O.
"""

from __future__ import annotations

from datetime import UTC, datetime

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobLevel
from job_tracker_api.infrastructure.ingestion_parsers import (
    _as_int,
    _as_str,
    _fold,
    html_to_text,
)

EMPREGOS_SEARCH_URL = "https://gatewayb2c.empregos.com.br/searchjob/v2/elastic/search"
EMPREGOS_JOB_URL = "https://www.empregos.com.br/vaga/{job_id}"
EMPREGOS_PAGE_SIZE = 200
# Newest-first ordering means a bounded page window covers fresh postings;
# the 6h cron cadence picks up the rest over time.
EMPREGOS_MAX_PAGES = 5


def _posted_at(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _location(item: dict[str, object]) -> str:
    locations = item.get("location")
    if not isinstance(locations, list) or not locations:
        return ""
    first = locations[0]
    if not isinstance(first, dict):
        return ""
    city = _as_str(first.get("city"))
    state = _as_str(first.get("stateAbbreviation")) or _as_str(first.get("state"))
    if city and state:
        return f"{city}, {state}"
    return city or state


def _level(item: dict[str, object]) -> JobLevel | None:
    role = item.get("role")
    if not isinstance(role, dict):
        return None
    label = _fold(_as_str(role.get("hierarchicalLevel")))
    if not label:
        return None
    if "estagi" in label or "aprendiz" in label or "trainee" in label:
        return JobLevel.INTERN
    if "auxil" in label or "assistente" in label or "junior" in label:
        return JobLevel.JUNIOR
    if "senior" in label or "sr" in label.split():
        return JobLevel.SENIOR
    if "ger" in label or "diretoria" in label or "lider" in label:
        return JobLevel.LEAD
    if "pleno" in label or "analista" in label or "especialista" in label:
        return JobLevel.MID
    return None


def parse_empregos_search(payload: object) -> tuple[IngestedJob, ...]:
    """Parse one ``searchjob/v2/elastic/search`` response page."""
    if not isinstance(payload, dict):
        raise ValueError("empregos payload is not an object")
    collection = payload.get("jobPostingCollection")
    if not isinstance(collection, list):
        raise ValueError("empregos payload has no jobPostingCollection list")
    jobs: list[IngestedJob] = []
    for item in collection:
        if not isinstance(item, dict):
            continue
        reference_id = _as_int(item.get("referenceId"))
        title = _as_str(item.get("title"))
        company_obj = item.get("company")
        company = _as_str(company_obj.get("name")) if isinstance(company_obj, dict) else ""
        if reference_id is None or not title or not company:
            continue
        workplace = _as_str(item.get("workplaceTypes")).lower()
        jobs.append(
            IngestedJob(
                url=EMPREGOS_JOB_URL.format(job_id=reference_id),
                title=title,
                company=company,
                location=_location(item) or "Brasil",
                external_id=f"empregos-{reference_id}",
                description=html_to_text(_as_str(item.get("description"))),
                remote="remoto" in workplace,
                posted_at=_posted_at(item.get("createdAt")),
                level=_level(item),
            )
        )
    return tuple(jobs)

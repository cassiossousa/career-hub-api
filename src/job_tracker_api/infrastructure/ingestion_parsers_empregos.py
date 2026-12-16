"""Parser for the Empregos.com.br public search API payloads.

``POST https://gatewayb2c.empregos.com.br/searchjob/v2/elastic/search``
returns ``jobPostingCollection`` items with ``referenceId``, ``title``,
``company.name``, ``location[]``, ``workplaceTypes``, ``role``,
``description`` (HTML), ``createdAt`` (ISO), and ``salary``. Pure
function — no I/O.
"""

from __future__ import annotations

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobLevel, SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers import (
    _as_int,
    _as_str,
    _fold,
    _parse_iso_datetime,
    html_emphasis_terms,
    html_to_text,
)

EMPREGOS_SEARCH_URL = "https://gatewayb2c.empregos.com.br/searchjob/v2/elastic/search"
EMPREGOS_JOB_URL = "https://www.empregos.com.br/vaga/{job_id}"
EMPREGOS_PAGE_SIZE = 200
# Newest-first ordering means a bounded page window covers fresh postings;
# the 6h cron cadence picks up the rest over time.
EMPREGOS_MAX_PAGES = 5
# Match-aware mode bound: keywords x pages multiplies requests, so the
# configured keyword list is capped (config-gated, see fetcher).
EMPREGOS_MAX_KEYWORDS = 5


def _location(item: dict[str, object]) -> str:
    locations = item.get("location")
    if not isinstance(locations, list) or not locations:
        return ""
    first = locations[0]
    if not isinstance(first, dict):
        return ""
    city = _as_str(first.get("city"))
    state = _as_str(first.get("stateAbbreviation")) or _as_str(first.get("state"))
    return ", ".join(part for part in (city, state) if part)


_LEVEL_KEYWORDS: tuple[tuple[tuple[str, ...], JobLevel], ...] = (
    (("estagi", "aprendiz", "trainee"), JobLevel.INTERN),
    (("auxil", "assistente", "junior"), JobLevel.JUNIOR),
    (("senior", "sr"), JobLevel.SENIOR),
    (("ger", "diretoria", "lider"), JobLevel.LEAD),
    (("pleno", "analista", "especialista"), JobLevel.MID),
)


def _level(item: dict[str, object]) -> JobLevel | None:
    role = item.get("role")
    if not isinstance(role, dict):
        return None
    label = _fold(_as_str(role.get("hierarchicalLevel")))
    if not label:
        return None
    words = label.split()
    for keywords, level in _LEVEL_KEYWORDS:
        if any(keyword in label for keyword in keywords):
            return level
    if "sr" in words:
        return JobLevel.SENIOR
    return None


def _extra_sections(item: dict[str, object]) -> str:
    """Structured side-fields -> labeled plain-text blocks for the description."""
    blocks: list[str] = []
    for key, label in (
        ("requiredQualification", "Qualificação exigida"),
        ("academicFormation", "Formação acadêmica"),
        ("benefits", "Benefícios"),
    ):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            blocks.append(f"{label}:\n{value.strip()}")
    return "\n\n".join(blocks)


def _source_score(item: dict[str, object]) -> float | None:
    value = item.get("score")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if value >= 0 else None


def _positive_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return int(value)


def _salary(item: dict[str, object]) -> tuple[int | None, int | None]:
    """``salary: {min, max}`` — zeros mean undisclosed."""
    salary = item.get("salary")
    if not isinstance(salary, dict):
        return None, None
    return _positive_int(salary.get("min")), _positive_int(salary.get("max"))


def _job_description(item: dict[str, object]) -> str:
    return "\n\n".join(
        part
        for part in (
            html_to_text(_as_str(item.get("description"))),
            _extra_sections(item),
        )
        if part
    )


def _salary_fields(item: dict[str, object]) -> tuple[int | None, int | None, SalaryPeriod | None]:
    salary_min, salary_max = _salary(item)
    # Empregos quotes CLT compensation monthly.
    period = SalaryPeriod.MONTHLY if salary_min is not None else None
    return salary_min, salary_max, period


def _parse_job(item: dict[str, object]) -> IngestedJob | None:
    fields = _required_fields(item)
    if fields is None:
        return None
    reference_id, title, company = fields
    workplace = _as_str(item.get("workplaceTypes")).lower()
    salary_min, salary_max, salary_period = _salary_fields(item)
    return IngestedJob(
        url=EMPREGOS_JOB_URL.format(job_id=reference_id),
        title=title,
        company=company,
        location=_location(item) or "Brasil",
        external_id=f"empregos-{reference_id}",
        description=_job_description(item),
        remote="remoto" in workplace,
        posted_at=_parse_iso_datetime(item.get("createdAt")),
        level=_level(item),
        salary_min=salary_min,
        salary_max=salary_max,
        currency="BRL",
        salary_period=salary_period,
        contract_type=_as_str(item.get("contractForm")) or None,
        source_score=_source_score(item),
        tags=("pcd",) if item.get("pcd") is True else (),
        emphasized=html_emphasis_terms(_as_str(item.get("description"))),
    )


def _required_fields(item: dict[str, object]) -> tuple[int, str, str] | None:
    reference_id = _as_int(item.get("referenceId"))
    title = _as_str(item.get("title"))
    company_obj = item.get("company")
    company = _as_str(item.get("displayName")) or (
        _as_str(company_obj.get("name")) if isinstance(company_obj, dict) else ""
    )
    if reference_id is None or not title or not company:
        return None
    return reference_id, title, company


def parse_empregos_search(payload: object) -> tuple[IngestedJob, ...]:
    """Parse one ``searchjob/v2/elastic/search`` response page."""
    if not isinstance(payload, dict):
        raise ValueError("empregos payload is not an object")
    collection = payload.get("jobPostingCollection")
    if not isinstance(collection, list):
        raise ValueError("empregos payload has no jobPostingCollection list")
    jobs = [
        job
        for item in collection
        if isinstance(item, dict) and (job := _parse_job(item)) is not None
    ]
    return tuple(jobs)

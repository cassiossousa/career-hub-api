"""Parser for Sólides MCP ``buscar_vagas`` tool payloads.

The official public MCP server (``mcp.solides.com.br/ats/candidate``)
returns a JSON object with a ``vagas`` list; each item carries ``id``,
``titulo``, ``empresa``, ``local``, ``modalidade``, ``senioridade``,
``contrato``, ``salario``, ``publicado_em`` (ISO date), ``beneficios``,
``habilidades``, ``areas``, ``link_candidatura`` and ``descricao``
(HTML). Pure function — no I/O.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobLevel, SalaryPeriod
from job_tracker_api.domain.validation import TAG_MAX_COUNT
from job_tracker_api.infrastructure.ingestion_parsers import (
    _as_str,
    _fold,
    html_emphasis_terms,
    html_to_text,
    normalize_mixed_separators,
    slugify_tag,
)
from job_tracker_api.infrastructure.ingestion_salary import _salary_period

_SALARY_RE = re.compile(r"R\$\s*([0-9][0-9.,]*)")
_SALARY_CEILING_RE = re.compile(r"\bate\b")
_SALARY_FLOOR_RE = re.compile(r"\ba partir\b")


def _posted_at(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


_LEVEL_RULES: tuple[tuple[str, JobLevel], ...] = (
    ("estagio", JobLevel.INTERN),
    ("junior", JobLevel.JUNIOR),
    ("pleno", JobLevel.MID),
    ("senior", JobLevel.SENIOR),
    ("especialista", JobLevel.LEAD),
    ("principal", JobLevel.LEAD),
)


def _level(value: object) -> JobLevel | None:
    label = _fold(_as_str(value))
    if not label:
        return None
    for needle, level in _LEVEL_RULES:
        if needle in label:
            return level
    return None


def _parse_amount(token: str) -> int | None:
    """Normalize a salary numeral to integer BRL, truncating cents.

    Handles Brazilian (``6.878,65``) and US-style (``6878.65`` — what the
    MCP emits) decimals plus plain thousands (``7.000``). A lone dot is
    a decimal mark only when followed by exactly two digits.
    """
    token = token.strip().rstrip(".,")
    normalized = normalize_mixed_separators(token)
    if normalized is None:
        normalized = _fallback_normalize(token)
    try:
        amount = int(float(normalized))
    except ValueError:
        return None
    return amount if amount > 0 else None


def _fallback_normalize(token: str) -> str:
    last_dot = token.rfind(".")
    last_comma = token.rfind(",")
    if last_comma != -1:
        return token.replace(".", "").replace(",", ".")
    if last_dot != -1 and len(token) - last_dot - 1 == 2:
        return token
    return token.replace(".", "").replace(",", "")


def _salary_amounts(label: str) -> list[int]:
    return [
        amount
        for match in _SALARY_RE.finditer(label)
        if (amount := _parse_amount(match.group(1))) is not None
    ]


def _single_amount(label: str, amount: int) -> tuple[int | None, int | None]:
    folded = _fold(label)
    if _SALARY_CEILING_RE.search(folded):
        return None, amount
    if _SALARY_FLOOR_RE.search(folded):
        return amount, None
    return amount, amount


def _salary(value: object) -> tuple[int | None, int | None]:
    """Parse a Brazilian salary string like 'R$ 7.000' or a range.

    ``Até R$ X`` is an upper bound and ``A partir de R$ X`` a lower one —
    the open side stays ``None``. Returns ``(None, None)`` for 'Não
    informado' and other non-numeric labels.
    """
    label = _as_str(value)
    if not label or "informado" in label.lower():
        return None, None
    amounts = _salary_amounts(label)
    if not amounts:
        return None, None
    if len(amounts) == 1:
        return _single_amount(label, amounts[0])
    low, high = min(amounts), max(amounts)
    return low, high


def _tags(*values: object) -> tuple[str, ...]:
    """Comma-separated Sólides label fields -> slug tags (deduped, capped)."""
    parts = (part for value in values for part in _as_str(value).split(","))
    tags: list[str] = []
    seen: set[str] = set()
    for part in parts:
        slug = slugify_tag(part)
        if not slug or slug in seen:
            continue
        seen.add(slug)
        tags.append(slug)
        if len(tags) >= TAG_MAX_COUNT:
            return tuple(tags)
    return tuple(tags)


def _vaga_location(item: dict[str, object]) -> str:
    return _as_str(item.get("local")) or "Brasil"


def _vaga_contract(item: dict[str, object]) -> str | None:
    return _as_str(item.get("contrato")) or None


def _vaga_remote(modalidade: str, home_office: str) -> bool:
    return "remoto" in modalidade or "sim" in home_office or "true" in home_office


def _vaga_tags(item: dict[str, object]) -> tuple[str, ...]:
    tags = _tags(item.get("habilidades"), item.get("areas"))
    if item.get("pcd") in (True, "true", "1"):
        return tuple(sorted({*tags, "pcd"}))
    return tags


def _salary_period_for(label: str) -> SalaryPeriod | None:
    """Cadence stated in the label, else monthly — Sólides quotes CLT pay."""
    return _salary_period(label) or SalaryPeriod.MONTHLY


def _vaga_to_ingested_job(item: dict[str, object]) -> IngestedJob | None:
    job_id = item.get("id")
    title = _as_str(item.get("titulo"))
    company = _as_str(item.get("empresa"))
    url = _as_str(item.get("link_candidatura"))
    if job_id is None or not title or not company or not url:
        return None
    salary_label = _as_str(item.get("salario"))
    salary_min, salary_max = _salary(item.get("salario"))
    modalidade = _as_str(item.get("modalidade")).lower()
    home_office = _as_str(item.get("home_office")).lower()
    raw_description = _as_str(item.get("descricao"))
    return IngestedJob(
        url=url,
        title=title,
        company=company,
        location=_vaga_location(item),
        external_id=f"solides-{job_id}",
        description=html_to_text(raw_description),
        remote=_vaga_remote(modalidade, home_office),
        posted_at=_posted_at(item.get("publicado_em")),
        level=_level(item.get("senioridade")),
        salary_min=salary_min,
        salary_max=salary_max,
        currency="BRL",
        salary_period=_salary_period_for(salary_label) if salary_min is not None else None,
        contract_type=_vaga_contract(item),
        tags=_vaga_tags(item),
        emphasized=html_emphasis_terms(raw_description),
    )


def parse_solides_vagas(payload: object) -> tuple[IngestedJob, ...]:
    """Parse the decoded JSON payload of a ``buscar_vagas`` tool call."""
    if not isinstance(payload, dict):
        raise ValueError("solides payload is not an object")
    vagas = payload.get("vagas")
    if not isinstance(vagas, list):
        raise ValueError("solides payload has no vagas list")
    jobs: list[IngestedJob] = []
    for item in vagas:
        if not isinstance(item, dict):
            continue
        job = _vaga_to_ingested_job(item)
        if job is not None:
            jobs.append(job)
    return tuple(jobs)

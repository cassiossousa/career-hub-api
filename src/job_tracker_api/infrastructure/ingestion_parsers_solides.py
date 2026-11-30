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
from job_tracker_api.domain.job_types import JobLevel
from job_tracker_api.domain.validation import TAG_MAX_COUNT, TAG_MAX_LENGTH
from job_tracker_api.infrastructure.ingestion_parsers import (
    _as_str,
    _fold,
    html_to_text,
)

_SALARY_RE = re.compile(r"R\$\s*([0-9][0-9.,]*)")
_SALARY_CEILING_RE = re.compile(r"\bate\b")
_SALARY_FLOOR_RE = re.compile(r"\ba partir\b")
_NON_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _posted_at(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def _level(value: object) -> JobLevel | None:
    label = _fold(_as_str(value))
    if not label:
        return None
    if "estagio" in label:
        return JobLevel.INTERN
    if "junior" in label:
        return JobLevel.JUNIOR
    if "pleno" in label:
        return JobLevel.MID
    if "senior" in label:
        return JobLevel.SENIOR
    if "especialista" in label or "principal" in label:
        return JobLevel.LEAD
    return None


def _parse_amount(token: str) -> int | None:
    """Normalize a salary numeral to integer BRL, truncating cents.

    Handles Brazilian (``6.878,65``) and US-style (``6878.65`` — what the
    MCP emits) decimals plus plain thousands (``7.000``). A lone dot is
    a decimal mark only when followed by exactly two digits.
    """
    token = token.strip().rstrip(".,")
    last_dot = token.rfind(".")
    last_comma = token.rfind(",")
    if last_dot != -1 and last_comma != -1:
        normalized = (
            token.replace(".", "").replace(",", ".")
            if last_comma > last_dot
            else token.replace(",", "")
        )
    elif last_comma != -1:
        normalized = token.replace(".", "").replace(",", ".")
    elif last_dot != -1 and len(token) - last_dot - 1 == 2:
        normalized = token
    else:
        normalized = token.replace(".", "").replace(",", "")
    try:
        amount = int(float(normalized))
    except ValueError:
        return None
    return amount if amount > 0 else None


def _salary(value: object) -> tuple[int | None, int | None]:
    """Parse a Brazilian salary string like 'R$ 7.000' or a range.

    ``Até R$ X`` is an upper bound and ``A partir de R$ X`` a lower one —
    the open side stays ``None``. Returns ``(None, None)`` for 'Não
    informado' and other non-numeric labels.
    """
    label = _as_str(value)
    if not label or "informado" in label.lower():
        return None, None
    amounts = []
    for match in _SALARY_RE.finditer(label):
        amount = _parse_amount(match.group(1))
        if amount is not None:
            amounts.append(amount)
    if not amounts:
        return None, None
    if len(amounts) == 1:
        amount = amounts[0]
        folded = _fold(label)
        if _SALARY_CEILING_RE.search(folded):
            return None, amount
        if _SALARY_FLOOR_RE.search(folded):
            return amount, None
        return amount, amount
    low, high = min(amounts), max(amounts)
    return low, high


def _slugify(label: str) -> str:
    """Fold accents/case and reduce a label to a bounded slug tag."""
    slug = _NON_SLUG_RE.sub("-", _fold(label)).strip("-")
    return slug[:TAG_MAX_LENGTH].rstrip("-")


def _tags(*values: object) -> tuple[str, ...]:
    """Comma-separated Sólides label fields -> slug tags (deduped, capped)."""
    tags: list[str] = []
    seen: set[str] = set()
    for value in values:
        for part in _as_str(value).split(","):
            slug = _slugify(part)
            if not slug or slug in seen:
                continue
            seen.add(slug)
            tags.append(slug)
            if len(tags) >= TAG_MAX_COUNT:
                return tuple(tags)
    return tuple(tags)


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
        job_id = item.get("id")
        title = _as_str(item.get("titulo"))
        company = _as_str(item.get("empresa"))
        url = _as_str(item.get("link_candidatura"))
        if job_id is None or not title or not company or not url:
            continue
        external_id = f"solides-{job_id}"
        salary_min, salary_max = _salary(item.get("salario"))
        modalidade = _as_str(item.get("modalidade")).lower()
        jobs.append(
            IngestedJob(
                url=url,
                title=title,
                company=company,
                location=_as_str(item.get("local")) or "Brasil",
                external_id=external_id,
                description=html_to_text(_as_str(item.get("descricao"))),
                remote="remoto" in modalidade,
                posted_at=_posted_at(item.get("publicado_em")),
                level=_level(item.get("senioridade")),
                salary_min=salary_min,
                salary_max=salary_max,
                tags=_tags(item.get("habilidades"), item.get("areas")),
            )
        )
    return tuple(jobs)

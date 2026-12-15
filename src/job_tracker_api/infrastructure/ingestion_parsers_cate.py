"""Parser for the Cate (Prefeitura de São Paulo) vacancies listing HTML.

``GET https://cate.prefeitura.sp.gov.br/wp-admin/admin-ajax.php?action=get_vagas_filtro[&pagina=N]``
returns an HTML partial of ``.card-vaga`` elements carrying ``data-id``,
company (``.empresa-vaga``), title (``.titulo-vaga``), address
(``.endereco-vaga``), tag chips (salary / modality / contract) and a
``Publicada em: dd/mm/yyyy`` date. Pure function — no I/O.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from bs4 import BeautifulSoup
from bs4.element import Tag

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobLevel, SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers import (
    _fold,
    html_emphasis_terms,
    html_to_text,
)
from job_tracker_api.infrastructure.ingestion_salary import _salary_period

CATE_BASE_URL = "https://cate.prefeitura.sp.gov.br"
CATE_LISTING_URL = f"{CATE_BASE_URL}/vagas-de-emprego/"
CATE_AJAX_URL = f"{CATE_BASE_URL}/wp-admin/admin-ajax.php"
# Per-vaga detail is a modal fed by admin-ajax; there is no public
# permalink, so the detail endpoint doubles as the canonical job URL —
# it is unique per ``data-id`` and required because ``upsert_seen``
# matches on ``url`` OR ``(source, external_id)``.
CATE_JOB_URL = f"{CATE_AJAX_URL}?action=get_vaga_descricao_sidebar&id={{job_id}}"

_SALARY_RE = re.compile(r"R\$\s*([0-9.]+)(?:,(\d{2}))?")
_MODALITY_TAGS = {"presencial", "remoto", "hibrido", "híbrido"}
_PUBLISHED_RE = re.compile(r"Publicada em:\s*(\d{2}/\d{2}/\d{4})")


def _published_at(card_text: str) -> datetime | None:
    match = _PUBLISHED_RE.search(card_text)
    if match is None:
        return None
    try:
        return datetime.strptime(match.group(1), "%d/%m/%Y").replace(tzinfo=UTC)
    except ValueError:
        return None


def _salary_amount(tag: str) -> int | None:
    """First salary-chip amount in a tag; ``None`` when absent/undigitized."""
    match = _SALARY_RE.search(tag)
    if match is None:
        return None
    digits = "".join(ch for ch in match.group(1) if ch.isdigit())
    return int(digits) if digits else None


def _salary(tags: list[str]) -> tuple[int | None, int | None, SalaryPeriod | None]:
    for tag in tags:
        amount = _salary_amount(tag)
        if amount is None:
            continue
        if amount <= 0:
            return None, None, None
        # Cate chips quote municipal CLT pay monthly unless stated.
        return amount, amount, _salary_period(tag) or SalaryPeriod.MONTHLY
    return None, None, None


_LEVEL_RULES: tuple[tuple[JobLevel, tuple[str, ...]], ...] = (
    (JobLevel.INTERN, ("estagi", "jovem aprendiz", "aprendiz")),
    (JobLevel.JUNIOR, ("auxiliar", "assistente", "junior")),
    (JobLevel.SENIOR, ("senior", "sr.")),
    (JobLevel.LEAD, ("gerente", "gerência", "coordenador")),
    (JobLevel.MID, ("analista", "especialista", "pleno")),
)


def _level(tags: list[str], title: str) -> JobLevel | None:
    label = _fold(" ".join([title, *tags]))
    for level, needles in _LEVEL_RULES:
        if any(needle in label for needle in needles):
            return level
    return None


def _el_text(card: Tag, selector: str, separator: str = "") -> str:
    el = card.select_one(selector)
    return el.get_text(separator, strip=True) if el is not None else ""


def _card_tags(card: Tag) -> list[str]:
    return [text for span in card.select(".tags span") if (text := span.get_text(strip=True))]


def _modality(tags: list[str]) -> str:
    return next((tag.lower() for tag in tags if tag.lower() in _MODALITY_TAGS), "")


def _cate_card(card: Tag) -> IngestedJob | None:
    job_id = card.get("data-id")
    company = _el_text(card, ".empresa-vaga")
    title = _el_text(card, ".titulo-vaga")
    if not job_id or not company or not title:
        return None
    address = _el_text(card, ".endereco-vaga")
    tags = _card_tags(card)
    salary_min, salary_max, salary_period = _salary(tags)
    modality = _modality(tags)
    published_text = _el_text(card, ".data-publicacao", " ")
    description_parts = [part for part in (address, " | ".join(tags)) if part]
    return IngestedJob(
        url=CATE_JOB_URL.format(job_id=job_id),
        title=title,
        company=company,
        location="São Paulo, SP",
        external_id=f"cate-{job_id}",
        description="\n".join(description_parts),
        remote="remoto" in modality,
        posted_at=_published_at(published_text),
        level=_level(tags, title),
        salary_min=salary_min,
        salary_max=salary_max,
        currency="BRL",
        salary_period=salary_period,
    )


def parse_cate_vagas(html: str) -> tuple[IngestedJob, ...]:
    """Parse one ``get_vagas_filtro`` HTML partial into IngestedJob tuples."""
    soup = BeautifulSoup(html, "html.parser")
    jobs: list[IngestedJob] = []
    for card in soup.select(".card-vaga"):
        job = _cate_card(card)
        if job is not None:
            jobs.append(job)
    return tuple(jobs)


def parse_cate_vaga_detail_parts(html: str) -> tuple[str | None, tuple[str, ...]]:
    """Detail text plus bolded emphasis terms from the same cleaned body."""
    soup = BeautifulSoup(html, "html.parser")
    body = soup.select_one(".desc-vaga-body")
    if body is None:
        return None, ()
    for tag in body.select(".desc-vaga-header, .alert-cursos, button, svg, script, style"):
        tag.decompose()
    text = html_to_text(str(body))
    emphasized = html_emphasis_terms(str(body))
    return (text or None), emphasized


def parse_cate_vaga_detail(html: str) -> str | None:
    """Extract the posting text from a ``get_vaga_descricao_sidebar`` payload.

    The ajax endpoint wraps the markup in ``{"status": "ok", "html": ...}``;
    callers decode the JSON envelope first. Inside ``.desc-vaga-body`` the
    header chrome, share buttons, and course-promo alert are UI noise —
    they are decomposed before text extraction so the stored description
    carries only the vaga content ("Sobre a vaga", requirements, benefits).
    """
    return parse_cate_vaga_detail_parts(html)[0]

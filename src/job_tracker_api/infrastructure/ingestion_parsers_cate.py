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

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobLevel
from job_tracker_api.infrastructure.ingestion_parsers import _fold, html_to_text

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


def _salary(tags: list[str]) -> tuple[int | None, int | None]:
    for tag in tags:
        match = _SALARY_RE.search(tag)
        if match is None:
            continue
        digits = "".join(ch for ch in match.group(1) if ch.isdigit())
        if not digits:
            continue
        amount = int(digits)
        if amount <= 0:
            return None, None
        return amount, amount
    return None, None


def _level(tags: list[str], title: str) -> JobLevel | None:
    label = _fold(" ".join([title, *tags]))
    if "estagi" in label or "jovem aprendiz" in label or "aprendiz" in label:
        return JobLevel.INTERN
    if "auxiliar" in label or "assistente" in label or "junior" in label:
        return JobLevel.JUNIOR
    if "senior" in label or "sr." in label:
        return JobLevel.SENIOR
    if "gerente" in label or "gerência" in label or "coordenador" in label:
        return JobLevel.LEAD
    if "analista" in label or "especialista" in label or "pleno" in label:
        return JobLevel.MID
    return None


def parse_cate_vagas(html: str) -> tuple[IngestedJob, ...]:
    """Parse one ``get_vagas_filtro`` HTML partial into IngestedJob tuples."""
    soup = BeautifulSoup(html, "html.parser")
    jobs: list[IngestedJob] = []
    for card in soup.select(".card-vaga"):
        job_id = card.get("data-id")
        company_el = card.select_one(".empresa-vaga")
        title_el = card.select_one(".titulo-vaga")
        company = company_el.get_text(strip=True) if company_el else ""
        title = title_el.get_text(strip=True) if title_el else ""
        if not job_id or not company or not title:
            continue
        address_el = card.select_one(".endereco-vaga")
        address = address_el.get_text(strip=True) if address_el else ""
        tags = [
            span.get_text(strip=True)
            for span in card.select(".tags span")
            if span.get_text(strip=True)
        ]
        salary_min, salary_max = _salary(tags)
        modality = next((tag.lower() for tag in tags if tag.lower() in _MODALITY_TAGS), "")
        published_el = card.select_one(".data-publicacao")
        published_text = published_el.get_text(" ", strip=True) if published_el else ""
        description_parts = [part for part in (address, " | ".join(tags)) if part]
        jobs.append(
            IngestedJob(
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
            )
        )
    return tuple(jobs)


def parse_cate_vaga_detail(html: str) -> str | None:
    """Extract the posting text from a ``get_vaga_descricao_sidebar`` payload.

    The ajax endpoint wraps the markup in ``{"status": "ok", "html": ...}``;
    callers decode the JSON envelope first. Inside ``.desc-vaga-body`` the
    header chrome, share buttons, and course-promo alert are UI noise —
    they are decomposed before text extraction so the stored description
    carries only the vaga content ("Sobre a vaga", requirements, benefits).
    """
    soup = BeautifulSoup(html, "html.parser")
    body = soup.select_one(".desc-vaga-body")
    if body is None:
        return None
    for tag in body.select(".desc-vaga-header, .alert-cursos, button, svg, script, style"):
        tag.decompose()
    text = html_to_text(str(body))
    return text or None

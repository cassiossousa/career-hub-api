"""Provider-aware resolution of the human-facing application URL.

Each ATS exposes the application form at a different URL than the job
posting. ``apply_url_for`` maps a job URL to the URL a human (or the
fill extension) should open to actually apply. Providers without a
distinct apply URL return the job URL unchanged. See
``.agents/context/0039-apply-fill-extension.md``.
"""

from __future__ import annotations

from urllib.parse import urlparse

from job_tracker_api.domain.apply_forms import ApplyProvider

_SOLIDES_VAGA_HOST_SUFFIX = "vagas.solides.com.br"
_SOLIDES_APPLY_BASE = "https://perfil.vagas.solides.com.br/curriculo"


def _is_solides_host(host: str) -> bool:
    return host == _SOLIDES_VAGA_HOST_SUFFIX or host.endswith(f".{_SOLIDES_VAGA_HOST_SUFFIX}")


def _vacancy_segment(segments: list[str]) -> str | None:
    if len(segments) >= 2 and segments[0] == "vaga" and segments[1].isdigit():
        return segments[1]
    return None


def _solides_vacancy_id(job_url: str) -> str | None:
    """Extract the numeric vacancy id from a ``{company}.vagas.solides.com.br/vaga/{id}`` URL."""
    parsed = urlparse(job_url)
    if not _is_solides_host(parsed.netloc.lower()):
        return None
    segments = [segment for segment in parsed.path.split("/") if segment]
    return _vacancy_segment(segments)


def apply_url_for(provider: ApplyProvider, job_url: str) -> str:
    """Return the application-form URL for ``job_url`` under ``provider``.

    Sólides job pages live on ``{company}.vagas.solides.com.br/vaga/{id}``
    while the application wizard lives on ``perfil.vagas.solides.com.br``;
    every other provider's job URL already is (or links to) its form.
    """
    if provider is ApplyProvider.SOLIDES:
        vacancy_id = _solides_vacancy_id(job_url)
        if vacancy_id is not None:
            return f"{_SOLIDES_APPLY_BASE}?vacancyId={vacancy_id}"
    return job_url

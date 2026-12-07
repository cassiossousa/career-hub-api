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


def _is_lever_host(host: str) -> bool:
    return host == "lever.co" or host.endswith(".lever.co")


def _lever_apply_url(job_url: str) -> str | None:
    """Map ``jobs.lever.co/{site}/{id}`` to its ``/apply`` form URL."""
    parsed = urlparse(job_url)
    host = parsed.netloc.lower()
    if not _is_lever_host(host):
        return None
    segments = [segment for segment in parsed.path.split("/") if segment]
    if len(segments) < 2:
        return None
    site, posting = segments[0], segments[1]
    if len(segments) > 2 and segments[2] == "apply":
        return job_url
    return f"https://{host}/{site}/{posting}/apply"


def apply_url_for(provider: ApplyProvider, job_url: str) -> str:
    """Return the application-form URL for ``job_url`` under ``provider``.

    Sólides job pages live on ``{company}.vagas.solides.com.br/vaga/{id}``
    while the application wizard lives on ``perfil.vagas.solides.com.br``;
    Lever postings live at ``jobs.lever.co/{site}/{id}`` while the form
    lives under ``/apply``; every other provider's job URL already is (or
    links to) its form.
    """
    if provider is ApplyProvider.SOLIDES:
        vacancy_id = _solides_vacancy_id(job_url)
        if vacancy_id is not None:
            return f"{_SOLIDES_APPLY_BASE}?vacancyId={vacancy_id}"
    if provider is ApplyProvider.LEVER:
        lever_url = _lever_apply_url(job_url)
        if lever_url is not None:
            return lever_url
    return job_url

"""Singleton portfolio endpoints: GET document map, PUT per-locale upsert.

Also hosts the unauthenticated public read endpoint for spoken languages —
portfolio content is public by nature; Bearer auth protects writes only
(see ``.agents/context/0026-public-portfolio-languages.md``).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from job_tracker_api.api.dependencies import (
    get_github_projects_service_optional,
    get_portfolio_service,
    get_skill_service,
    require_api_key,
)
from job_tracker_api.api.schemas import (
    GithubProjectSchema,
    PortfolioDocument,
    PortfolioLanguagePublicResponse,
    PortfolioLanguagesResponse,
    PortfolioResponse,
    PortfolioSiteDocumentSchema,
    PortfolioSiteResponse,
    error_response_docs,
)
from job_tracker_api.api.schemas.portfolio import LocaleSchema
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.github_projects import (
    BASE_LOCALE,
    GithubProjectsNotConfiguredError,
    GithubProjectsUnavailableError,
)
from job_tracker_api.domain.portfolio import (
    Portfolio,
    PortfolioContent,
    PortfolioFilters,
)
from job_tracker_api.domain.skill_text_match import (
    SkillPhraseMatcher,
    compile_skill_matcher,
)
from job_tracker_api.domain.skills import TechnicalSkill
from job_tracker_api.domain.validation import PortfolioNotFoundError
from job_tracker_api.services.github_projects import (
    GithubProjectsService,
    project_skill_names,
)
from job_tracker_api.services.portfolio import PortfolioService
from job_tracker_api.services.skills import SkillService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)
public_router = APIRouter(route_class=SessionCommitRoute)

PortfolioServiceDep = Annotated[PortfolioService, Depends(get_portfolio_service)]
SkillServiceDep = Annotated[SkillService, Depends(get_skill_service)]


def _to_response(portfolio: Portfolio) -> PortfolioResponse:
    data = {
        "id": int(portfolio.id),
        "filters": portfolio.filters.to_dict(),
        "documents": {locale: content.to_dict() for locale, content in portfolio.documents.items()},
        "created_at": portfolio.created_at,
        "updated_at": portfolio.updated_at,
    }
    return PortfolioResponse.model_validate(data)


@router.get(
    "/api/portfolio",
    response_model=PortfolioResponse,
    responses=error_response_docs(401, 404, 500),
)
def get_portfolio(service: PortfolioServiceDep) -> PortfolioResponse:
    return _to_response(service.get_portfolio())


@router.put(
    "/api/portfolio",
    response_model=PortfolioResponse,
    responses=error_response_docs(400, 401, 413, 422, 500),
)
def put_portfolio(body: PortfolioDocument, service: PortfolioServiceDep) -> PortfolioResponse:
    content_data = body.model_dump(exclude={"locale", "filters"})
    content = PortfolioContent.from_dict(content_data)
    filters = (
        PortfolioFilters.from_dict(body.filters.model_dump()) if body.filters is not None else None
    )
    return _to_response(service.upsert_portfolio(body.locale, content, filters))


@public_router.get(
    "/api/portfolio/languages",
    response_model=PortfolioLanguagesResponse,
    responses=error_response_docs(422, 500),
)
def get_portfolio_languages(
    service: PortfolioServiceDep,
    locale: Annotated[LocaleSchema, Query()] = "en",
) -> PortfolioLanguagesResponse:
    """Public read: display-resolved languages across all locale documents.

    Languages are collected from every stored document (deduplicated by
    language+proficiency) and resolved for ``locale``. Returns an
    empty list — never 404 — when no portfolio exists yet.
    """
    try:
        portfolio = service.get_portfolio()
    except PortfolioNotFoundError:
        return PortfolioLanguagesResponse(languages=[])

    seen: set[tuple[str, str]] = set()
    resolved: list[PortfolioLanguagePublicResponse] = []
    for content in portfolio.documents.values():
        for language in content.languages:
            key = (language.language.value, language.proficiency)
            if key in seen:
                continue
            seen.add(key)
            resolved.append(
                PortfolioLanguagePublicResponse(
                    language=language.language,
                    proficiency=language.proficiency,
                    name=language.display_name(locale),
                    proficiency_label=language.display_proficiency(locale),
                )
            )
    return PortfolioLanguagesResponse(languages=resolved)


def _site_document(content: PortfolioContent, locale: str) -> PortfolioSiteDocumentSchema:
    """Public site shape: content minus ``projects``, languages display-resolved.

    ``projects`` is excluded — GitHub owns project data (ADR 0041). Each
    document's languages resolve against its own locale, matching the
    per-document semantics of the stored labels.
    """
    data = content.to_dict()
    data.pop("projects")
    data["languages"] = [
        {
            "language": language.language,
            "proficiency": language.proficiency,
            "name": language.display_name(locale),
            "proficiency_label": language.display_proficiency(locale),
        }
        for language in content.languages
    ]
    return PortfolioSiteDocumentSchema.model_validate(data)


def _site_projects(
    github: GithubProjectsService | None,
    locales: list[str],
    matcher: SkillPhraseMatcher,
    catalog: list[TechnicalSkill],
) -> dict[str, list[GithubProjectSchema]]:
    """Localized GitHub projects per site locale; degradable to empty.

    Documents are the critical payload — a missing service, missing
    ``GITHUB_USERNAME``, or an upstream failure yields an empty/partial
    map rather than failing the whole site read (ADR 0047). Each project
    carries catalog-derived ``skills`` like ``GET /api/github/projects``.
    """
    if github is None:
        return {}
    projects: dict[str, list[GithubProjectSchema]] = {}
    for locale in locales:
        try:
            feed = github.list_projects(locale)
        except (GithubProjectsNotConfiguredError, GithubProjectsUnavailableError):
            continue
        projects[locale] = [
            GithubProjectSchema.model_validate(
                {
                    **project.to_dict(),
                    "skills": project_skill_names(project, matcher, catalog),
                }
            )
            for project in feed
        ]
    return projects


@public_router.get(
    "/api/portfolio/site",
    response_model=PortfolioSiteResponse,
    responses=error_response_docs(404, 500),
)
def get_portfolio_site(
    service: PortfolioServiceDep,
    skills: SkillServiceDep,
    github: Annotated[
        GithubProjectsService | None, Depends(get_github_projects_service_optional)
    ] = None,
) -> PortfolioSiteResponse:
    """Public read: all locale documents shaped for the portfolio site.

    Unlike ``GET /api/portfolio`` this is unauthenticated and strips
    ``filters`` and timestamps. ``projects`` carries the GitHub-sourced
    project feed localized per document locale (plus the base locale) —
    GitHub remains the project source of truth (ADR 0041, amended by
    ADR 0047). 404 when no portfolio exists — the site falls back to its
    bundled snapshot on any non-2xx.
    """
    portfolio = service.get_portfolio()
    documents = {
        locale: _site_document(content, locale) for locale, content in portfolio.documents.items()
    }
    locales = sorted({*documents, BASE_LOCALE})
    catalog = skills.list_catalog()
    matcher = compile_skill_matcher(catalog)
    return PortfolioSiteResponse(
        documents=documents,
        projects=_site_projects(github, locales, matcher, catalog),
    )

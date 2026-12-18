"""GitHub projects feed: fetch repos + READMEs, normalize, cache.

Replaces career-hub's ``sync-github-projects.mjs`` + browser-side GitHub
fetching; normalization lives in ``services/github_readme.py``. Resilience
follows the github-readme-stats precedent: the TTL cache serves stale data
when GitHub is unavailable; only a cold cache + upstream failure raises
``GithubProjectsUnavailableError``. See
``.agents/context/0041-public-github-projects.md`` and ADR 0047.

Projects are localized per request: a frontmatter ``locales:`` map on the
base README declares each locale's variant path (authoritative when
present); otherwise ``README.<locale>.md`` siblings are fetched, overlaying
the editorial fields (title, description, summary, highlights) with
per-field fallback to the base README.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence

from job_tracker_api.domain.github_projects import (
    BASE_LOCALE,
    DEFAULT_CACHE_TTL_SECONDS,
    MAX_PROJECTS_FETCHED,
    GithubApiError,
    GithubProject,
    GithubProjectsNotConfiguredError,
    GithubProjectsSource,
    GithubProjectsUnavailableError,
    GithubRepo,
    localized_readme_filename,
)
from job_tracker_api.domain.skill_text_match import SkillPhraseMatcher
from job_tracker_api.domain.skills import TechnicalSkill
from job_tracker_api.services.github_readme import (
    normalize_repo,
    readme_declared_locales,
)


class GithubProjectsService:
    """Fetch + normalize the owner's featured GitHub projects, with TTL cache.

    ``clock`` is injectable for tests; ``source`` is the domain protocol
    (``GithubProjectsSource``) so tests can stub GitHub entirely. The cache
    is keyed by locale — each locale gets its own TTL entry and stale
    fallback.
    """

    def __init__(
        self,
        source: GithubProjectsSource,
        *,
        username: str = "",
        ttl_seconds: float = DEFAULT_CACHE_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._source = source
        self._username = username
        self._ttl = ttl_seconds
        self._clock = clock
        self._cache: dict[str, tuple[float, tuple[GithubProject, ...]]] = {}

    def list_projects(self, locale: str = BASE_LOCALE) -> tuple[GithubProject, ...]:
        """Featured projects for ``locale``, fresh within TTL.

        Stale-tolerant on upstream errors: a warm cache for ``locale`` is
        served when GitHub fails; a cold cache raises
        ``GithubProjectsUnavailableError``.
        """
        if not self._username:
            raise GithubProjectsNotConfiguredError("GITHUB_USERNAME is not configured")
        now = self._clock()
        cached = self._cache.get(locale)
        if cached is not None and now - cached[0] < self._ttl:
            return cached[1]
        try:
            projects = self._fetch(locale)
        except GithubApiError as exc:
            if cached is not None:
                return cached[1]
            raise GithubProjectsUnavailableError(str(exc)) from exc
        self._cache[locale] = (now, projects)
        return projects

    def _fetch(self, locale: str) -> tuple[GithubProject, ...]:
        repos = self._source.list_repos(self._username)
        featured = [repo for repo in repos if repo.is_featured][:MAX_PROJECTS_FETCHED]
        return tuple(self._normalize(repo, locale) for repo in featured)

    def _normalize(self, repo: GithubRepo, locale: str) -> GithubProject:
        readme = self._safe_readme(repo)
        return normalize_repo(repo, readme, self._safe_localized_readme(repo, locale, readme))

    def _safe_readme(self, repo: GithubRepo) -> str | None:
        """A missing/unreadable README degrades to repo-metadata fallbacks."""
        try:
            return self._source.get_readme(self._username, repo.name)
        except GithubApiError:
            return None

    def _safe_localized_readme(
        self, repo: GithubRepo, locale: str, readme: str | None
    ) -> str | None:
        """Localized README variant; the base locale has none to fetch.

        A frontmatter ``locales:`` map on the base README is authoritative —
        locales it omits get no variant fetch. Without the map, the
        ``README.<locale>.md`` sibling convention applies.
        """
        if locale == BASE_LOCALE:
            return None
        declared = readme_declared_locales(readme, repo_name=repo.name)
        filename = localized_readme_filename(locale) if declared is None else declared.get(locale)
        if filename is None:
            return None
        try:
            return self._source.get_readme_variant(self._username, repo.name, filename)
        except GithubApiError:
            return None


def project_skill_names(
    project: GithubProject,
    matcher: SkillPhraseMatcher,
    catalog: Sequence[TechnicalSkill],
) -> list[str]:
    """Canonical catalog skill names evidenced by the project's text.

    Scans the same editorial fields the portfolio derivation uses —
    summary, highlights, technologies — and returns names in catalog
    order so the output is deterministic.
    """
    texts = (*project.summary, *project.highlights, *project.technologies)
    names = {skill.name for text in texts if text for skill in matcher.match(text)}
    return [skill.name for skill in catalog if skill.name in names]

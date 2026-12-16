"""GitHub projects feed: fetch repos + READMEs, normalize, cache.

Replaces career-hub's ``sync-github-projects.mjs`` + browser-side GitHub
fetching; normalization lives in ``services/github_readme.py``. Resilience
follows the github-readme-stats precedent: the TTL cache serves stale data
when GitHub is unavailable; only a cold cache + upstream failure raises
``GithubProjectsUnavailableError``. See
``.agents/context/0041-public-github-projects.md``.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from job_tracker_api.domain.github_projects import (
    DEFAULT_CACHE_TTL_SECONDS,
    MAX_PROJECTS_FETCHED,
    GithubApiError,
    GithubProject,
    GithubProjectsNotConfiguredError,
    GithubProjectsSource,
    GithubProjectsUnavailableError,
    GithubRepo,
)
from job_tracker_api.services.github_readme import normalize_repo


class GithubProjectsService:
    """Fetch + normalize the owner's featured GitHub projects, with TTL cache.

    ``clock`` is injectable for tests; ``source`` is the domain protocol
    (``GithubProjectsSource``) so tests can stub GitHub entirely.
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
        self._cached: tuple[float, tuple[GithubProject, ...]] | None = None

    def list_projects(self) -> tuple[GithubProject, ...]:
        """Featured projects, fresh within TTL, stale-tolerant on upstream errors."""
        if not self._username:
            raise GithubProjectsNotConfiguredError("GITHUB_USERNAME is not configured")
        now = self._clock()
        if self._cached is not None and now - self._cached[0] < self._ttl:
            return self._cached[1]
        try:
            projects = self._fetch()
        except GithubApiError as exc:
            if self._cached is not None:
                return self._cached[1]
            raise GithubProjectsUnavailableError(str(exc)) from exc
        self._cached = (now, projects)
        return projects

    def _fetch(self) -> tuple[GithubProject, ...]:
        repos = self._source.list_repos(self._username)
        featured = [repo for repo in repos if repo.is_featured][:MAX_PROJECTS_FETCHED]
        return tuple(normalize_repo(repo, self._safe_readme(repo)) for repo in featured)

    def _safe_readme(self, repo: GithubRepo) -> str | None:
        """A missing/unreadable README degrades to repo-metadata fallbacks."""
        try:
            return self._source.get_readme(self._username, repo.name)
        except GithubApiError:
            return None

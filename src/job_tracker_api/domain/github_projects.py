"""GitHub projects read model: repo facts + README-derived editorial fields.

The public portfolio's project list is sourced from GitHub (repos plus
their READMEs) instead of the portfolio document — see
``.agents/context/0041-public-github-projects.md``. These dataclasses are
the normalized wire shape; raw HTTP lives in ``infrastructure/github.py``
and README/frontmatter normalization in ``services/github_projects.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

# Same marker semantics as career-hub's sync script: repos carrying these
# topics (or README frontmatter ``featured: true``) are portfolio projects.
FEATURED_TOPICS = ("featured", "resume")
# Topics that describe curation, not technology — excluded from the
# language+topics stack fallback (mirrors ``extractStack`` in githubMapper).
NON_TECH_TOPICS = frozenset({"featured", "portfolio", "demo", "resume"})
# Bound README fan-out: featured repos are few, but cap defensively.
MAX_PROJECTS_FETCHED = 50
DEFAULT_CACHE_TTL_SECONDS = 1800
# Localized editorial content lives in ``README.<locale>.md`` siblings of the
# default README; fields missing there fall back to the base README.
BASE_LOCALE = "en"


def localized_readme_filename(locale: str) -> str:
    """Sibling README filename carrying ``locale`` editorial content."""
    return f"README.{locale}.md"


class GithubApiError(RuntimeError):
    """Raised by the GitHub gateway on transport/HTTP failures."""


class GithubProjectsUnavailableError(RuntimeError):
    """Raised when the GitHub upstream cannot serve the project list."""


class GithubProjectsNotConfiguredError(RuntimeError):
    """Raised when the feed has no ``GITHUB_USERNAME`` to query."""


@dataclass(frozen=True, slots=True)
class GithubRepo:
    """Raw repo facts as returned by the GitHub REST API (subset used)."""

    name: str
    html_url: str
    description: str | None = None
    homepage: str | None = None
    stargazers_count: int = 0
    language: str | None = None
    topics: tuple[str, ...] = ()

    @property
    def is_featured(self) -> bool:
        return any(topic in FEATURED_TOPICS for topic in self.topics)


@dataclass(frozen=True, slots=True)
class GithubProject:
    """One normalized portfolio project (repo + README merge result)."""

    slug: str
    title: str
    description: str
    repo_url: str
    demo_url: str | None = None
    stars: int | None = None
    technologies: tuple[str, ...] = ()
    summary: tuple[str, ...] = ()
    highlights: tuple[str, ...] = ()
    topics: tuple[str, ...] = ()
    category: str | None = None
    featured: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "slug": self.slug,
            "title": self.title,
            "description": self.description,
            "repo_url": self.repo_url,
            "demo_url": self.demo_url,
            "stars": self.stars,
            "technologies": list(self.technologies),
            "summary": list(self.summary),
            "highlights": list(self.highlights),
            "topics": list(self.topics),
            "category": self.category,
            "featured": self.featured,
        }


class GithubProjectsSource(Protocol):
    """Persistence-free gateway to GitHub: repo listing + README fetch."""

    def list_repos(self, username: str) -> tuple[GithubRepo, ...]:
        """All repos for ``username`` (public metadata only)."""
        ...

    def get_readme(self, owner: str, repo: str) -> str | None:
        """Raw README markdown, or None when the repo has none."""
        ...

    def get_readme_variant(self, owner: str, repo: str, filename: str) -> str | None:
        """Raw markdown of ``filename`` (e.g. ``README.pt-BR.md``), or None."""

"""Unit tests for the GitHub projects feed: parsing, normalization, cache."""

from __future__ import annotations

from typing import TypedDict, Unpack

import pytest

from job_tracker_api.domain.github_projects import (
    GithubApiError,
    GithubProject,
    GithubProjectsNotConfiguredError,
    GithubProjectsUnavailableError,
    GithubRepo,
)
from job_tracker_api.services.github_projects import GithubProjectsService
from job_tracker_api.services.github_readme import normalize_repo


class RepoOverrides(TypedDict, total=False):
    html_url: str
    description: str | None
    homepage: str | None
    stargazers_count: int
    language: str | None
    topics: tuple[str, ...]


def repo(name: str = "demo-app", **overrides: Unpack[RepoOverrides]) -> GithubRepo:
    return GithubRepo(
        name=name,
        html_url=overrides.get("html_url", "https://github.com/octo/demo-app"),
        description=overrides.get("description", "A demo"),
        homepage=overrides.get("homepage", ""),
        stargazers_count=overrides.get("stargazers_count", 10),
        language=overrides.get("language", "TypeScript"),
        topics=overrides.get("topics", ("featured", "resume", "react")),
    )


class StubSource:
    """Scripted GithubProjectsSource double."""

    def __init__(
        self,
        repos: tuple[GithubRepo, ...] = (),
        readmes: dict[str, str | None] | None = None,
        localized_readmes: dict[tuple[str, str], str | None] | None = None,
        fail: bool = False,
    ) -> None:
        self.repos = repos
        self.readmes = readmes or {}
        self.localized_readmes = localized_readmes or {}
        self.fail = fail
        self.readme_calls: list[tuple[str, str]] = []
        self.variant_calls: list[tuple[str, str, str]] = []

    def list_repos(self, username: str) -> tuple[GithubRepo, ...]:
        if self.fail:
            raise GithubApiError("boom")
        return self.repos

    def get_readme(self, owner: str, name: str) -> str | None:
        self.readme_calls.append((owner, name))
        if self.fail:
            raise GithubApiError("boom")
        return self.readmes.get(name)

    def get_readme_variant(self, owner: str, name: str, filename: str) -> str | None:
        self.variant_calls.append((owner, name, filename))
        if self.fail:
            raise GithubApiError("boom")
        return self.localized_readmes.get((name, filename))


class TestNormalize:
    def test_frontmatter_wins_over_repo_metadata(self) -> None:
        project = normalize_repo(repo(), "---\ntitle: T\n---\n")
        assert project.slug == "demo-app"
        assert project.title == "T"
        assert project.repo_url == "https://github.com/octo/demo-app"
        assert project.stars == 10
        assert project.featured is True  # 'featured' in topics

    def test_fallbacks_without_readme(self) -> None:
        project = normalize_repo(
            repo(
                homepage="https://demo.example.com",
                topics=("featured", "react", "typescript"),
                language="Python",
            ),
            None,
        )
        assert project.title == "demo-app"
        assert project.description == "A demo"
        assert project.demo_url == "https://demo.example.com"
        assert project.technologies == ("Python", "react", "typescript")
        assert project.summary == ()
        assert project.featured is True

    def test_tech_stack_excludes_curation_topics(self) -> None:
        project = normalize_repo(
            repo(language=None, topics=("featured", "resume", "portfolio", "demo", "go")),
            None,
        )
        assert project.technologies == ("go",)

    def test_zero_stars_becomes_none(self) -> None:
        project = normalize_repo(repo(stargazers_count=0), None)
        assert project.stars is None

    def test_frontmatter_featured_flag(self) -> None:
        project = normalize_repo(repo(topics=("resume",)), "---\nfeatured: true\n---\n")
        assert project.featured is True

    def test_frontmatter_topics_cannot_erase_repo_featured_marker(self) -> None:
        """Regression: frontmatter ``topics:`` replaces repo topics for display,
        but the curation marker must still come from the repo itself."""
        project = normalize_repo(
            repo(topics=("resume", "python")),
            "---\ntopics: [react]\n---\n",
        )
        assert project.topics == ("react",)
        assert project.featured is True


class TestService:
    def test_empty_username_raises_not_configured(self) -> None:
        service = GithubProjectsService(StubSource(), username="")
        with pytest.raises(GithubProjectsNotConfiguredError):
            service.list_projects()

    def test_filters_to_featured_repos_and_normalizes(self) -> None:
        source = StubSource(
            repos=(
                repo(name="featured-one", topics=("featured",)),
                repo(name="plain-repo", topics=("react",)),
                repo(name="resume-repo", topics=("resume",)),
            ),
            readmes={"featured-one": "---\ntitle: One\n---\n"},
        )
        service = GithubProjectsService(source, username="octo")
        projects = service.list_projects()
        assert [p.slug for p in projects] == ["featured-one", "resume-repo"]
        assert projects[0].title == "One"
        # README fetched with the configured username as owner.
        assert source.readme_calls == [("octo", "featured-one"), ("octo", "resume-repo")]

    def test_readme_failure_degrades_to_metadata(self) -> None:
        class FlakyReadme(StubSource):
            def get_readme(self, owner: str, name: str) -> str | None:
                raise GithubApiError("readme boom")

        source = FlakyReadme(repos=(repo(topics=("featured",)),))
        service = GithubProjectsService(source, username="octo")
        (project,) = service.list_projects()
        assert project.title == "demo-app"
        assert project.technologies  # language+topics fallback

    def test_cache_hit_within_ttl(self) -> None:
        source = StubSource(repos=(repo(topics=("featured",)),))
        now = [0.0]
        service = GithubProjectsService(
            source, username="octo", ttl_seconds=60, clock=lambda: now[0]
        )
        first = service.list_projects()
        now[0] = 30.0
        source.repos = ()
        assert service.list_projects() == first

    def test_stale_served_on_upstream_failure(self) -> None:
        source = StubSource(repos=(repo(topics=("featured",)),))
        now = [0.0]
        service = GithubProjectsService(
            source, username="octo", ttl_seconds=60, clock=lambda: now[0]
        )
        first = service.list_projects()
        now[0] = 120.0  # past TTL
        source.fail = True
        assert service.list_projects() == first

    def test_cold_cache_upstream_failure_raises(self) -> None:
        service = GithubProjectsService(StubSource(fail=True), username="octo")
        with pytest.raises(GithubProjectsUnavailableError):
            service.list_projects()

    def test_projects_are_github_project_dataclass(self) -> None:
        service = GithubProjectsService(
            StubSource(repos=(repo(topics=("featured",)),)), username="octo"
        )
        (project,) = service.list_projects()
        assert isinstance(project, GithubProject)


class TestLocalizedProjects:
    BASE_README = """---
summary:
  - Base summary
highlights:
  - Base highlight
---
# demo-app

Base description.
"""
    PT_README = """---
summary:
  - Resumo traduzido
---
# demo-app

Descrição traduzida.
"""

    def test_localized_fields_override_with_fallback(self) -> None:
        source = StubSource(
            repos=(repo(topics=("featured",)),),
            readmes={"demo-app": self.BASE_README},
            localized_readmes={("demo-app", "README.pt-BR.md"): self.PT_README},
        )
        service = GithubProjectsService(source, username="octo")
        (project,) = service.list_projects("pt-BR")
        assert project.summary == ("Resumo traduzido",)
        # highlights missing from the localized README fall back to base.
        assert project.highlights == ("Base highlight",)
        assert project.description == "Descrição traduzida."
        assert project.technologies  # locale-neutral fields untouched
        assert source.variant_calls == [("octo", "demo-app", "README.pt-BR.md")]

    def test_base_locale_fetches_no_variant(self) -> None:
        source = StubSource(
            repos=(repo(topics=("featured",)),),
            readmes={"demo-app": self.BASE_README},
        )
        service = GithubProjectsService(source, username="octo")
        service.list_projects()
        assert source.variant_calls == []

    def test_missing_variant_falls_back_to_base(self) -> None:
        source = StubSource(
            repos=(repo(topics=("featured",)),),
            readmes={"demo-app": self.BASE_README},
        )
        service = GithubProjectsService(source, username="octo")
        (project,) = service.list_projects("pt-BR")
        assert project.summary == ("Base summary",)
        assert project.description == "Base description."

    def test_variant_failure_degrades_to_base(self) -> None:
        class FlakyVariant(StubSource):
            def get_readme_variant(self, owner: str, name: str, filename: str) -> str | None:
                raise GithubApiError("variant boom")

        source = FlakyVariant(
            repos=(repo(topics=("featured",)),),
            readmes={"demo-app": self.BASE_README},
        )
        service = GithubProjectsService(source, username="octo")
        (project,) = service.list_projects("pt-BR")
        assert project.summary == ("Base summary",)

    def test_cache_is_per_locale(self) -> None:
        source = StubSource(
            repos=(repo(topics=("featured",)),),
            readmes={"demo-app": self.BASE_README},
            localized_readmes={("demo-app", "README.pt-BR.md"): self.PT_README},
        )
        now = [0.0]
        service = GithubProjectsService(
            source, username="octo", ttl_seconds=60, clock=lambda: now[0]
        )
        en = service.list_projects("en")
        pt = service.list_projects("pt-BR")
        assert en[0].summary == ("Base summary",)
        assert pt[0].summary == ("Resumo traduzido",)
        now[0] = 30.0
        source.repos = ()
        assert service.list_projects("en") == en
        assert service.list_projects("pt-BR") == pt

    def test_stale_served_per_locale(self) -> None:
        source = StubSource(
            repos=(repo(topics=("featured",)),),
            readmes={"demo-app": self.BASE_README},
        )
        now = [0.0]
        service = GithubProjectsService(
            source, username="octo", ttl_seconds=60, clock=lambda: now[0]
        )
        first = service.list_projects("pt-BR")
        now[0] = 120.0
        source.fail = True
        assert service.list_projects("pt-BR") == first
        # A locale with no warm cache still raises on cold failure.
        with pytest.raises(GithubProjectsUnavailableError):
            service.list_projects("fr")

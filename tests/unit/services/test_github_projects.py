"""Unit tests for the GitHub projects feed: parsing, normalization, cache."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.github_projects import (
    GithubApiError,
    GithubProject,
    GithubProjectsUnavailableError,
    GithubRepo,
)
from job_tracker_api.services.github_projects import GithubProjectsService
from job_tracker_api.services.github_readme import normalize_repo, parse_readme


def repo(
    name: str = "demo-app",
    *,
    html_url: str = "https://github.com/octo/demo-app",
    description: str | None = "A demo",
    homepage: str | None = "",
    stargazers_count: int = 10,
    language: str | None = "TypeScript",
    topics: tuple[str, ...] = ("featured", "resume", "react"),
) -> GithubRepo:
    return GithubRepo(
        name=name,
        html_url=html_url,
        description=description,
        homepage=homepage,
        stargazers_count=stargazers_count,
        language=language,
        topics=topics,
    )


class StubSource:
    """Scripted GithubProjectsSource double."""

    def __init__(
        self,
        repos: tuple[GithubRepo, ...] = (),
        readmes: dict[str, str | None] | None = None,
        fail: bool = False,
    ) -> None:
        self.repos = repos
        self.readmes = readmes or {}
        self.fail = fail
        self.readme_calls: list[tuple[str, str]] = []

    def list_repos(self, username: str) -> tuple[GithubRepo, ...]:
        if self.fail:
            raise GithubApiError("boom")
        return self.repos

    def get_readme(self, owner: str, name: str) -> str | None:
        self.readme_calls.append((owner, name))
        if self.fail:
            raise GithubApiError("boom")
        return self.readmes.get(name)


class TestParseReadme:
    def test_frontmatter_overrides_sections(self) -> None:
        readme = """---
title: Custom Title
demo: https://demo.example.com
technologies: [React, Vite]
summary:
  - First point
  - Second point
highlights:
  - Highlight one
category: fullstack
featured: true
---
# Heading

Description line.

## Tech Stack

- Ignored: section loses to frontmatter

## Project Summary

- Also ignored
"""
        parsed = parse_readme(readme)
        assert parsed.title == "Custom Title"
        assert parsed.demo == "https://demo.example.com"
        assert parsed.technologies == ("React", "Vite")
        assert parsed.summary == ("First point", "Second point")
        assert parsed.highlights == ("Highlight one",)
        assert parsed.category == "fullstack"
        assert parsed.featured is True
        assert parsed.description == "Description line."

    def test_empty_frontmatter_list_beats_section(self) -> None:
        """``??`` semantics: explicit ``summary: []`` must not fall back."""
        readme = """---
summary: []
---
## Project Summary

- Section bullet
"""
        assert parse_readme(readme).summary == ()

    def test_section_extraction_without_frontmatter(self) -> None:
        readme = """# App

Does things.

## Project Summary

- Does a thing
- Does another

## Architecture Highlights

- Scales well

## Tech Stack

- **React**: UI library
- TypeScript: Types
"""
        parsed = parse_readme(readme)
        assert parsed.description == "Does things."
        assert parsed.summary == ("Does a thing", "Does another")
        assert parsed.highlights == ("Scales well",)
        assert parsed.technologies == ("React", "TypeScript")

    def test_missing_readme_returns_empty(self) -> None:
        assert parse_readme(None) == parse_readme("")

    def test_malformed_yaml_frontmatter_is_ignored(self) -> None:
        readme = "---\n: bad: yaml: [\n---\n## Project Summary\n\n- Bullet\n"
        assert parse_readme(readme).summary == ("Bullet",)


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


class TestService:
    def test_empty_username_returns_empty(self) -> None:
        service = GithubProjectsService(StubSource(), username="")
        assert service.list_projects() == ()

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

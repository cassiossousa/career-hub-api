"""README frontmatter/section parsing tests (split from test_github_projects)."""

from __future__ import annotations

from typing import TypedDict, Unpack

import pytest

from job_tracker_api.domain.github_projects import GithubRepo
from job_tracker_api.services.github_readme import (
    normalize_repo,
    parse_readme,
    readme_declared_locales,
)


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

    def test_malformed_yaml_frontmatter_logs_warning_with_repo(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        readme = "---\n: bad: yaml: [\n---\n## Project Summary\n\n- Bullet\n"
        parse_readme(readme, repo_name="demo-app")
        out = capsys.readouterr().out
        assert "repo_name" in out
        assert "demo-app" in out

    def test_non_mapping_frontmatter_logs_warning(self, capsys: pytest.CaptureFixture[str]) -> None:
        readme = "---\n- just\n- a\n- list\n---\n# Demo\n"
        parse_readme(readme)
        assert "frontmatter" in capsys.readouterr().out

    def test_empty_frontmatter_logs_no_warning(self, capsys: pytest.CaptureFixture[str]) -> None:
        parse_readme("---\n\n---\n# Demo\n")
        assert capsys.readouterr().out == ""

    def test_locale_switcher_and_title_heading_are_not_description(self) -> None:
        readme = """---
title: demo
---
[English](README.md) | [Português (pt-BR)](README.pt-BR.md)

# demo

Real description line.
"""
        assert parse_readme(readme).description == "Real description line."

    def test_switcher_with_extra_prose_is_description(self) -> None:
        readme = """[English](README.md) | [Português (pt-BR)](README.pt-BR.md)

A normal intro line.
"""
        assert parse_readme(readme).description == "A normal intro line."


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

    def test_frontmatter_topics_ignored_repo_topics_win(self) -> None:
        """Topics come only from the GitHub repo Topics section; a frontmatter
        ``topics:`` field is ignored for display."""
        project = normalize_repo(
            repo(topics=("resume", "python")),
            "---\ntopics: [react]\n---\n",
        )
        assert project.topics == ("resume", "python")
        assert project.featured is True


class TestReadmeDeclaredLocales:
    def test_returns_locale_to_path_map(self) -> None:
        readme = "---\nlocales:\n  pt-BR: docs/README.pt.md\n  es: README.es.md\n---\n"
        assert readme_declared_locales(readme) == {
            "pt-BR": "docs/README.pt.md",
            "es": "README.es.md",
        }

    def test_missing_or_empty_readme_returns_none(self) -> None:
        assert readme_declared_locales(None) is None
        assert readme_declared_locales("") is None
        assert readme_declared_locales("# No frontmatter") is None

    def test_malformed_locales_returns_none(self) -> None:
        assert readme_declared_locales("---\nlocales: pt-BR\n---\n") is None
        assert readme_declared_locales("---\nlocales: []\n---\n") is None
        assert readme_declared_locales("---\nlocales:\n  pt-BR: 42\n---\n") is None

    def test_empty_map_returns_none(self) -> None:
        assert readme_declared_locales("---\nlocales: {}\n---\n") is None

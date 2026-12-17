"""README frontmatter/section parsing tests (split from test_github_projects)."""

from __future__ import annotations

from job_tracker_api.services.github_readme import parse_readme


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

"""Unit tests for compile_skill_matcher — deterministic phrase matching."""

from __future__ import annotations

from job_tracker_api.domain.skill_text_match import compile_skill_matcher
from job_tracker_api.domain.skills import TechnicalSkill

from .skill_fixtures import _skill


def _names(text: str, *skills: TechnicalSkill) -> list[str]:
    matcher = compile_skill_matcher(skills)
    return [skill.name for skill in matcher.match(text)]


class TestTokenBoundaries:
    def test_java_does_not_match_javascript(self) -> None:
        catalog = (_skill("Java", "backend", 1), _skill("JavaScript", "frontend", 2))
        assert _names("Built JavaScript widgets", *catalog) == ["JavaScript"]
        assert _names("Built Java services", *catalog) == ["Java"]

    def test_punctuation_adjacent_matches(self) -> None:
        catalog = (_skill("React", "frontend", 1),)
        assert _names("(React), React.", *catalog) == ["React"]

    def test_case_insensitive(self) -> None:
        catalog = (_skill("React", "frontend", 1),)
        assert _names("REACT and react", *catalog) == ["React"]

    def test_tech_punctuation_is_single_token(self) -> None:
        catalog = (
            _skill("Node.js", "backend", 1),
            _skill("C#", "backend", 2),
            _skill("C++", "backend", 3),
            _skill("CI/CD", "cloud", 4),
        )
        assert _names("Node.js, C#, C++ and CI/CD", *catalog) == [
            "Node.js",
            "C#",
            "C++",
            "CI/CD",
        ]

    def test_dotnet_matches_bare_and_suffixed(self) -> None:
        catalog = (_skill(".NET", "backend", 1),)
        assert _names("ASP.NET and .NET Core", *catalog) == [".NET"]
        assert _names("dotnet only", *catalog) == []

    def test_hyphen_and_space_normalize_together(self) -> None:
        catalog = (_skill("Full Stack", "frontend", 1),)
        assert _names("full-stack developer", *catalog) == ["Full Stack"]
        assert _names("full stack developer", *catalog) == ["Full Stack"]


class TestPhrases:
    def test_multiword_phrase(self) -> None:
        catalog = (_skill("Ruby on Rails", "backend", 1), _skill("Spring Boot", "backend", 2))
        assert _names("Shipped Ruby on Rails and Spring Boot services", *catalog) == [
            "Ruby on Rails",
            "Spring Boot",
        ]

    def test_longest_phrase_wins(self) -> None:
        catalog = (_skill("Spring", "backend", 1), _skill("Spring Boot", "backend", 2))
        assert _names("Spring Boot microservices", *catalog) == ["Spring Boot"]
        assert _names("plain Spring", *catalog) == ["Spring"]

    def test_partial_phrase_does_not_match(self) -> None:
        catalog = (_skill("Ruby on Rails", "backend", 1),)
        assert _names("Ruby on Ice", *catalog) == []

    def test_labels_are_match_phrases(self) -> None:
        catalog = (_skill("PostgreSQL", "databases", 1, labels={"pt-BR": "Postgres"}),)
        assert _names("usou Postgres em produção", *catalog) == ["PostgreSQL"]

    def test_duplicate_surface_does_not_double_count(self) -> None:
        catalog = (_skill("React", "frontend", 1, labels={"en": "React"}),)
        assert _names("React React", *catalog) == ["React"]

    def test_match_returns_catalog_order(self) -> None:
        catalog = (_skill("Zeta", "frontend", 1), _skill("Alpha", "frontend", 2))
        assert _names("Alpha and Zeta", *catalog) == ["Zeta", "Alpha"]

    def test_empty_text_and_no_phrases(self) -> None:
        assert compile_skill_matcher(()).match("anything") == ()
        assert _names("", _skill("React", "frontend", 1)) == []

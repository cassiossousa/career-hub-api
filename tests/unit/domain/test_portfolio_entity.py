"""Portfolio entity, document parsing, and language tests."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from job_tracker_api.domain import portfolio as port_domain
from job_tracker_api.domain import validation as val
from job_tracker_api.domain.portfolio import _humanize
from job_tracker_api.domain.portfolio_content import SkillGroup
from job_tracker_api.domain.portfolio_experience import ExperienceEntry
from job_tracker_api.domain.portfolio_projects import ProjectEntry

from .portfolio_fixtures import _base_basics


class TestPortfolioEntity:
    def test_portfolio_entity_validates_documents(self) -> None:
        content = port_domain.PortfolioContent(basics=_base_basics())
        portfolio = port_domain.Portfolio(
            id=val.PortfolioId(1),
            filters=port_domain.PortfolioFilters(),
            documents={"en": content, "pt-BR": content},
            created_at=datetime(2025, 1, 1, tzinfo=UTC),
            updated_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        assert set(portfolio.documents) == {"en", "pt-BR"}
        with pytest.raises(val.DomainValidationError):
            port_domain.Portfolio(
                id=val.PortfolioId(1),
                filters=port_domain.PortfolioFilters(),
                documents={},
                created_at=datetime(2025, 1, 1, tzinfo=UTC),
                updated_at=datetime(2025, 1, 1, tzinfo=UTC),
            )
        with pytest.raises(val.DomainValidationError):
            port_domain.Portfolio(
                id=val.PortfolioId(1),
                filters=port_domain.PortfolioFilters(),
                documents={"EN": content},
                created_at=datetime(2025, 1, 1, tzinfo=UTC),
                updated_at=datetime(2025, 1, 1, tzinfo=UTC),
            )
        docs = port_domain.documents_from({"en": content.to_dict(), "pt-BR": content.to_dict()})
        assert set(docs) == {"en", "pt-BR"}
        assert docs["en"].basics.full_name == "Ada Lovelace"

    def test_content_from_dict_skips_non_mapping_items(self) -> None:
        data = _base_basics().to_dict()
        doc = {
            "basics": data,
            "experience": [
                "junk",
                {
                    "company": "A",
                    "role": "r",
                    "location": None,
                    "start": "2020-01",
                    "end": None,
                    "bullets": [],
                },
            ],
            "skill_groups": "not-a-list",
            "projects": [42],
        }
        content = port_domain.PortfolioContent.from_dict(doc)
        assert len(content.experience) == 1
        assert content.skill_groups == ()
        assert content.projects == ()

    def test_languages_roundtrip_and_bound(self) -> None:
        language = port_domain.PortfolioLanguage(
            language=port_domain.LanguageName.ENGLISH,
            proficiency="c1",
            labels={"pt-BR": port_domain.LanguageLabels(name="Inglês", proficiency="Avançado")},
        )
        content = port_domain.PortfolioContent(basics=_base_basics(), languages=(language,))
        restored = port_domain.PortfolioContent.from_dict(content.to_dict())
        assert restored.languages == (language,)
        assert restored.languages[0].display_name("pt-BR") == "Inglês"
        with pytest.raises(val.DomainValidationError):
            port_domain.PortfolioContent(
                basics=_base_basics(),
                languages=tuple(
                    port_domain.PortfolioLanguage(
                        language=port_domain.LanguageName.ENGLISH,
                        proficiency="a1",
                    )
                    for _ in range(port_domain.MAX_PORTFOLIO_LANGUAGES + 1)
                ),
            )

    def test_content_collection_bounds_report_name_limit_and_unit(self) -> None:
        basics = _base_basics()
        experience = tuple(
            ExperienceEntry(company=f"C{i}", role="r", location=None, start="2020-01", end=None)
            for i in range(101)
        )
        skill_groups = tuple(SkillGroup(category=f"g{i}") for i in range(51))
        projects = tuple(ProjectEntry(slug=f"p{i}", title="t", summary="s") for i in range(201))
        languages = tuple(
            port_domain.PortfolioLanguage(
                language=port_domain.LanguageName.ENGLISH,
                proficiency="a1",
            )
            for _ in range(port_domain.MAX_PORTFOLIO_LANGUAGES + 1)
        )
        cases: list[tuple[str, tuple[object, ...], str]] = [
            ("experience", experience, "experience must have at most 100 entries"),
            ("skill_groups", skill_groups, "skill_groups must have at most 50 groups"),
            ("projects", projects, "projects must have at most 200 entries"),
            ("languages", languages, "languages must have at most 20 entries"),
            (
                "summary_skills",
                tuple(f"s{i}" for i in range(101)),
                "summary_skills must have at most 100 items",
            ),
        ]
        for field_name, value, message in cases:
            content = port_domain.PortfolioContent(basics=basics)
            object.__setattr__(content, field_name, value)
            with pytest.raises(val.DomainValidationError) as excinfo:
                port_domain.PortfolioContent.__post_init__(content)
            assert str(excinfo.value) == message

    def test_content_collection_at_limit_is_allowed(self) -> None:
        content = port_domain.PortfolioContent(
            basics=_base_basics(),
            experience=tuple(
                ExperienceEntry(company=f"C{i}", role="r", location=None, start="2020-01", end=None)
                for i in range(port_domain.MAX_EXPERIENCE_ENTRIES)
            ),
        )
        assert len(content.experience) == port_domain.MAX_EXPERIENCE_ENTRIES

    def test_documents_from_cleans_locale_keys(self) -> None:
        content = port_domain.PortfolioContent(basics=_base_basics())
        docs = port_domain.documents_from({" en ": content.to_dict()})
        assert set(docs) == {"en"}

    def test_documents_from_rejects_non_mapping_document(self) -> None:
        with pytest.raises(val.DomainValidationError):
            port_domain.documents_from({"en": "junk"})

    def test_content_summary_whitespace_becomes_empty(self) -> None:
        content = port_domain.PortfolioContent(basics=_base_basics(), summary="   ")
        assert content.summary == ""

    def test_content_from_dict_missing_optionals(self) -> None:
        doc = port_domain.PortfolioContent.from_dict({"basics": _base_basics().to_dict()})
        assert doc.summary == ""
        assert doc.summary_skills == ()
        assert doc.experience == ()


class TestPortfolioDetailBounds:
    """Field names inside validation messages and label resolution."""

    def test_summary_too_long_names_summary_field(self) -> None:
        with pytest.raises(val.DomainValidationError, match=r"^summary must be at most"):
            port_domain.PortfolioContent(
                basics=_base_basics(), summary="x" * (val.TEXT_MAX_LENGTH + 1)
            )

    def test_summary_skill_item_too_long_names_field(self) -> None:
        with pytest.raises(val.DomainValidationError, match=r"^summary_skill must be at most"):
            port_domain.PortfolioContent(basics=_base_basics(), summary_skills=("x" * 101,))

    def test_portfolio_empty_documents_message(self) -> None:
        with pytest.raises(val.DomainValidationError) as excinfo:
            port_domain.Portfolio(
                id=val.PortfolioId(1),
                filters=port_domain.PortfolioFilters(),
                documents={},
                created_at=datetime(2025, 1, 1, tzinfo=UTC),
                updated_at=datetime(2025, 1, 1, tzinfo=UTC),
            )
        assert str(excinfo.value) == "portfolio requires at least one locale document"

    def test_projects_survive_from_dict_roundtrip(self) -> None:
        project = ProjectEntry(slug="p1", title="T", summary="S")
        content = port_domain.PortfolioContent(basics=_base_basics(), projects=(project,))
        restored = port_domain.PortfolioContent.from_dict(content.to_dict())
        assert restored.projects == (project,)

    def test_humanize_replaces_underscores(self) -> None:
        assert _humanize("machine_learning") == "Machine learning"

    def test_label_entry_non_mapping_message(self) -> None:
        with pytest.raises(val.DomainValidationError) as excinfo:
            port_domain.PortfolioLanguage.from_dict(
                {
                    "language": "english",
                    "proficiency": "fluent",
                    "labels": {"en": "junk"},
                }
            )
        assert str(excinfo.value) == "labels must map locales to objects"

    def test_clean_label_entry_non_mapping_message(self) -> None:
        labels: dict[str, object] = {"en": "junk"}
        with pytest.raises(val.DomainValidationError) as excinfo:
            port_domain.clean_language_labels(labels)
        assert str(excinfo.value) == "labels must map locales to objects"

    def test_language_labels_invalid_locale_names_labels_field(self) -> None:
        with pytest.raises(val.DomainValidationError, match=r"^labels must match"):
            port_domain.clean_language_labels({"!!!": port_domain.LanguageLabels(name="x")})

    def test_language_labels_at_max_locales_allowed(self) -> None:
        locales = [f"{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(20)]
        labels = {
            locale: port_domain.LanguageLabels(name=f"n{i}") for i, locale in enumerate(locales)
        }
        cleaned = port_domain.clean_language_labels(labels)
        assert len(cleaned) == 20

    def test_language_labels_over_max_reports_limit(self) -> None:
        locales = [f"{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(21)]
        labels = {
            locale: port_domain.LanguageLabels(name=f"n{i}") for i, locale in enumerate(locales)
        }
        with pytest.raises(val.DomainValidationError) as excinfo:
            port_domain.clean_language_labels(labels)
        assert (
            str(excinfo.value)
            == f"labels must have at most {port_domain.MAX_LANGUAGE_LABEL_LOCALES} locales"
        )

    def test_language_labels_name_field_in_error(self) -> None:
        with pytest.raises(val.DomainValidationError, match=r"^labels\.name must be at most"):
            port_domain.LanguageLabels(name="x" * 101)

    def test_language_labels_proficiency_field_in_error(self) -> None:
        with pytest.raises(
            val.DomainValidationError, match=r"^labels\.proficiency must be at most"
        ):
            port_domain.LanguageLabels(proficiency="x" * 101)

    def test_language_labels_from_mapping_missing_fields_stay_none(self) -> None:
        labels = port_domain.LanguageLabels.from_mapping({})
        assert labels.name is None
        assert labels.proficiency is None

    def test_display_name_falls_back_past_blank_label(self) -> None:
        language = port_domain.PortfolioLanguage(
            language=port_domain.LanguageName.ENGLISH,
            proficiency="fluent",
            labels={
                "pt-BR": port_domain.LanguageLabels(proficiency="fluente"),
                "en": port_domain.LanguageLabels(name="English Name"),
            },
        )
        assert language.display_name("pt-BR") == "English Name"

"""Portfolio-language domain tests: enums, labels, display resolution."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

import pytest

from job_tracker_api.domain import portfolio as lang_domain
from job_tracker_api.domain import validation as val
from job_tracker_api.domain.portfolio import _clean_enum

PT = lang_domain.LanguageName.PORTUGUESE
EN = lang_domain.LanguageName.ENGLISH
NATIVE = "native"
C1 = "c1"


def _language(
    language: lang_domain.LanguageName = PT,
    proficiency: str = NATIVE,
    labels: Mapping[str, lang_domain.LanguageLabels] | None = None,
) -> lang_domain.PortfolioLanguage:
    return lang_domain.PortfolioLanguage(
        language=language, proficiency=proficiency, labels=labels or {}
    )


def _from_dict(data: dict[str, object]) -> lang_domain.PortfolioLanguage:
    return lang_domain.PortfolioLanguage.from_dict(data)


class TestPortfolioLanguage:
    def test_enum_coercion_and_roundtrip(self) -> None:
        language = _language()
        assert language.language is PT
        assert language.proficiency == NATIVE
        assert lang_domain.PortfolioLanguage.from_dict(language.to_dict()) == language
        with pytest.raises(ValueError, match="not a valid"):
            lang_domain.LanguageName("klingon")
        coerced = _from_dict({"language": "english", "proficiency": "c1"})
        assert coerced.language is EN
        assert coerced.proficiency == "c1"

    def test_proficiency_is_free_text_with_bounds(self) -> None:
        language = _from_dict({"language": "english", "proficiency": "fluent-ish"})
        assert language.proficiency == "fluent-ish"
        with pytest.raises(val.DomainValidationError, match="proficiency is required"):
            _language(proficiency="   ")
        with pytest.raises(val.DomainValidationError, match="at most"):
            _language(proficiency="x" * (lang_domain.PROFICIENCY_MAX_LENGTH + 1))

    def test_display_falls_back_to_en_then_humanized(self) -> None:
        language = _language(
            labels={
                "en": lang_domain.LanguageLabels(name="Portuguese", proficiency="Native speaker"),
                "pt-BR": lang_domain.LanguageLabels(name="Português"),
            }
        )
        assert language.display_name("pt-BR") == "Português"
        # pt-BR has no proficiency override -> 'en' override wins
        assert language.display_proficiency("pt-BR") == "Native speaker"
        assert language.display_name("en") == "Portuguese"
        # unknown locale -> 'en' fallback
        assert language.display_name("es") == "Portuguese"

    def test_display_humanizes_known_levels_without_labels(self) -> None:
        language = _language(language=lang_domain.LanguageName.SPANISH, proficiency=C1)
        assert language.display_name("pt-BR") == "Spanish"
        assert language.display_proficiency("en") == "C1"
        native = _language(proficiency="native")
        assert native.display_proficiency("en") == "Native"

    def test_display_returns_custom_proficiency_verbatim(self) -> None:
        language = _language(proficiency="DELE B2")
        assert language.display_proficiency("en") == "DELE B2"
        # per-locale override still wins over the raw value
        overridden = _language(
            proficiency="DELE B2",
            labels={"pt-BR": lang_domain.LanguageLabels(proficiency="Avançado")},
        )
        assert overridden.display_proficiency("pt-BR") == "Avançado"
        assert overridden.display_proficiency("en") == "DELE B2"

    def test_blank_labels_drop_and_empty_locale_drops(self) -> None:
        language = _from_dict(
            {
                "language": "portuguese",
                "proficiency": "native",
                "labels": {
                    "en": {"name": "  ", "proficiency": None},
                    "pt-BR": {"name": "Português", "proficiency": "Nativo"},
                },
            }
        )
        # 'en' entry had only blank fields -> removed entirely
        assert set(language.labels) == {"pt-BR"}
        assert language.display_name("en") == "Portuguese"
        assert language.display_proficiency("pt-BR") == "Nativo"

    def test_labels_bounds_and_locale_validation(self) -> None:
        with pytest.raises(val.DomainValidationError):
            _from_dict(
                {
                    "language": "english",
                    "proficiency": "b2",
                    "labels": {"en": {"name": "x" * 101}},
                }
            )
        with pytest.raises(val.DomainValidationError):
            _from_dict(
                {
                    "language": "english",
                    "proficiency": "b2",
                    "labels": {"EN": {"name": "x"}},
                }
            )
        with pytest.raises(val.DomainValidationError):
            _from_dict(
                {
                    "language": "english",
                    "proficiency": "b2",
                    "labels": {
                        f"{chr(97 + i // 26)}{chr(97 + i % 26)}": {"name": "x"}
                        for i in range(lang_domain.MAX_LANGUAGE_LABEL_LOCALES + 1)
                    },
                }
            )
        with pytest.raises(val.DomainValidationError):
            _from_dict(
                {
                    "language": "english",
                    "proficiency": "b2",
                    "labels": {"en": "not-an-object"},
                }
            )

    def test_from_dict_skips_missing_labels(self) -> None:
        language = _from_dict({"language": "english", "proficiency": "b2"})
        assert language.labels == {}
        assert language.display_name("en") == "English"
        assert language.display_proficiency("en") == "B2"


class TestCleanLanguageLabels:
    def test_none_labels_give_empty_mapping(self) -> None:
        assert lang_domain.clean_language_labels(None) == {}

    def test_raw_mapping_normalizes_entries(self) -> None:
        cleaned = lang_domain.clean_language_labels(
            {"en": {"name": "English", "proficiency": "Native"}}
        )
        labels = cleaned["en"]
        assert labels.name == "English"
        assert labels.proficiency == "Native"

    def test_non_mapping_labels_rejected(self) -> None:
        with pytest.raises(val.DomainValidationError, match="labels must map"):
            lang_domain.clean_language_labels({"en": "not-a-mapping"})

    def test_language_accepts_plain_string_enum(self) -> None:
        # __post_init__ coerces through _clean_enum for untyped callers.
        assert _clean_enum("english", lang_domain.LanguageName) is EN

    def test_uppercase_proficiency_still_humanizes(self) -> None:
        language = _language(proficiency="C1")
        assert language.display_proficiency("en") == "C1"

    def test_from_dict_non_mapping_labels_become_empty(self) -> None:
        language = _from_dict({"language": "english", "proficiency": "b2", "labels": "junk"})
        assert language.labels == {}

    def test_labels_result_is_read_only(self) -> None:
        cleaned = lang_domain.clean_language_labels({"en": {"name": "English"}})
        assert isinstance(cleaned, MappingProxyType)

    def test_duplicate_locales_after_cleaning_last_wins(self) -> None:
        cleaned = lang_domain.clean_language_labels(
            {"en": {"name": "First"}, " en ": {"name": "Second"}}
        )
        assert set(cleaned) == {"en"}
        assert cleaned["en"].name == "Second"

    def test_language_labels_field_bounds(self) -> None:
        with pytest.raises(val.DomainValidationError):
            lang_domain.LanguageLabels(name="n" * 101)
        with pytest.raises(val.DomainValidationError):
            lang_domain.LanguageLabels(proficiency="p" * 101)
        labels = lang_domain.LanguageLabels(name="n" * 100, proficiency="p" * 100)
        assert labels.name == "n" * 100

    def test_language_labels_from_mapping_coerces_values(self) -> None:
        labels = lang_domain.LanguageLabels.from_mapping({"name": 123, "proficiency": None})
        assert labels.name == "123"
        assert labels.proficiency is None

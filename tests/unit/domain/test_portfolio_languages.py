"""Portfolio-language domain tests: enums, labels, display resolution."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from job_tracker_api.domain import portfolio_languages as lang_domain
from job_tracker_api.domain import validation as val

PT = lang_domain.LanguageName.PORTUGUESE
EN = lang_domain.LanguageName.ENGLISH
NATIVE = lang_domain.LanguageProficiency.NATIVE
C1 = lang_domain.LanguageProficiency.C1


def _language(
    language: lang_domain.LanguageName = PT,
    proficiency: lang_domain.LanguageProficiency = NATIVE,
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
        assert language.proficiency is NATIVE
        assert lang_domain.PortfolioLanguage.from_dict(language.to_dict()) == language
        with pytest.raises(ValueError, match="not a valid"):
            lang_domain.LanguageName("klingon")
        with pytest.raises(ValueError, match="not a valid"):
            lang_domain.LanguageProficiency("fluent-ish")
        coerced = _from_dict({"language": "english", "proficiency": "c1"})
        assert coerced.language is EN
        assert coerced.proficiency is C1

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

    def test_display_humanizes_enum_without_labels(self) -> None:
        language = _language(language=lang_domain.LanguageName.SPANISH, proficiency=C1)
        assert language.display_name("pt-BR") == "Spanish"
        assert language.display_proficiency("en") == "C1"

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

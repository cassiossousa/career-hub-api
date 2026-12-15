"""Unit tests for skill-group label entities (locale -> label maps)."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.skill_groups import SkillGroupLabels
from job_tracker_api.domain.validation import MAX_SKILL_LABEL_LOCALES, DomainValidationError

_LOCALES = (
    "en",
    "pt-BR",
    "es",
    "fr",
    "de",
    "it",
    "ja",
    "ko",
    "zh",
    "nl",
    "pl",
    "ru",
    "sv",
    "no",
    "da",
    "fi",
    "cs",
    "el",
    "he",
    "ar",
    "th",
)


class TestSkillGroupLabels:
    def test_group_name_is_normalized(self) -> None:
        labels = SkillGroupLabels(group="  Back-End  ", labels={})
        assert labels.group == "back-end"

    def test_labels_are_cleaned(self) -> None:
        labels = SkillGroupLabels(
            group="backend",
            labels={"en": "  Backend  ", "pt-BR": "Back-end", "fr": "   "},
        )
        assert labels.labels["en"] == "Backend"
        assert labels.labels["pt-BR"] == "Back-end"
        assert "fr" not in labels.labels

    def test_blank_labels_map_is_empty(self) -> None:
        assert SkillGroupLabels(group="backend").labels == {}

    def test_locale_count_is_bounded(self) -> None:
        assert len(_LOCALES) == MAX_SKILL_LABEL_LOCALES + 1
        with pytest.raises(DomainValidationError, match="labels"):
            SkillGroupLabels(group="backend", labels=dict.fromkeys(_LOCALES, "x"))

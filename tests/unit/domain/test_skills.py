"""Unit tests for the technical-skill catalog domain rules."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.skill_groups import (
    SkillGroupDefinition,
    SkillGroupLabels,
)
from job_tracker_api.domain.skills import (
    DuplicateSkillError,
    SkillDraft,
    SkillPatch,
    TechnicalSkill,
    skill_name_key,
)
from job_tracker_api.domain.validation import (
    SKILL_GROUP_NAME_MAX_LENGTH,
    DomainValidationError,
    clean_labels,
    clean_skill_group_name,
)
from tests.support.fakes.builders import NOW

from .skill_fixtures import _skill


class TestCleanSkillGroupName:
    def test_normalizes_case_and_whitespace(self) -> None:
        assert clean_skill_group_name("  Frontend  ") == "frontend"
        assert clean_skill_group_name("Data-Engineering") == "data-engineering"

    def test_rejects_non_slug(self) -> None:
        for bad in ("not a group", "Under_score", "-lead", "trail-", "a" * 51, ""):
            with pytest.raises(DomainValidationError):
                clean_skill_group_name(bad)

    def test_accepts_max_length_slug(self) -> None:
        name = "a" * SKILL_GROUP_NAME_MAX_LENGTH
        assert clean_skill_group_name(name) == name


class TestSkillNameKey:
    def test_normalizes_case_and_whitespace(self) -> None:
        assert skill_name_key("  React   Native ") == "react native"
        assert skill_name_key("Node.js") == "node.js"


class TestSkillDraft:
    def test_valid(self) -> None:
        draft = SkillDraft(name="  React  ", group=" Frontend ")
        assert draft.name == "React"
        assert draft.group == "frontend"

    def test_blank_name_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillDraft(name="   ", group="frontend")

    def test_malformed_group_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillDraft(name="x", group="Not A Group")

    def test_name_too_long_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillDraft(name="x" * 101, group="frontend")


class TestSkillPatch:
    def test_partial_update(self) -> None:
        patch = SkillPatch(group="backend")
        assert patch.name is None
        assert patch.group == "backend"


class TestSkillGroupDefinition:
    def test_cleans_name_and_orders(self) -> None:
        group = SkillGroupDefinition(name=" Frontend ", position=0, created_at=NOW, updated_at=NOW)
        assert group.name == "frontend"

    def test_negative_position_rejected(self) -> None:
        with pytest.raises(DomainValidationError, match=r"^position must be non-negative$"):
            SkillGroupDefinition(name="frontend", position=-1, created_at=NOW, updated_at=NOW)


class TestLabels:
    def test_draft_accepts_and_cleans_labels(self) -> None:
        draft = SkillDraft(
            name="react",
            group="frontend",
            labels={"en": "  React  ", "pt-BR": "React", "fr": "   "},
        )
        assert draft.labels == {"en": "React", "pt-BR": "React"}

    def test_patch_labels_none_means_unchanged(self) -> None:
        assert SkillPatch(name="x").labels is None
        patch = SkillPatch(labels={"en": "React"})
        assert patch.labels == {"en": "React"}

    def test_skill_and_group_entities_clean_labels(self) -> None:
        skill = _skill("react", "frontend")
        assert dict(skill.labels) == {}
        labeled = TechnicalSkill(
            id=skill.id,
            name=skill.name,
            group=skill.group,
            created_at=NOW,
            updated_at=NOW,
            labels={"en": "React", "de": ""},
        )
        assert dict(labeled.labels) == {"en": "React"}
        group = SkillGroupLabels(group=" Frontend ", labels={"pt-BR": "Front-end"})
        assert group.group == "frontend"
        assert dict(group.labels) == {"pt-BR": "Front-end"}

    def test_invalid_locale_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillDraft(
                name="react",
                group="frontend",
                labels={"not a locale!": "x"},
            )

    def test_label_too_long_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillGroupLabels(group="frontend", labels={"en": "x" * 101})

    def test_too_many_locales_rejected(self) -> None:
        labels = {f"{chr(97 + i // 26)}{chr(97 + i % 26)}": "x" for i in range(21)}
        with pytest.raises(DomainValidationError):
            SkillGroupLabels(group="frontend", labels=labels)


class TestErrors:
    def test_duplicate_skill_is_conflict(self) -> None:
        assert issubclass(DuplicateSkillError, ValueError)


class TestCleanLabels:
    def test_none_returns_empty_mapping(self) -> None:
        assert dict(clean_labels(None)) == {}

    def test_locales_validated_and_labels_bounded(self) -> None:
        cleaned = clean_labels({"en": " React ", "pt-br": "React", "fr": "  "})
        assert dict(cleaned) == {"en": "React", "pt-br": "React"}
        with pytest.raises(DomainValidationError):
            clean_labels({"not a locale": "x"})
        with pytest.raises(DomainValidationError):
            clean_labels({"en": "x" * 101})

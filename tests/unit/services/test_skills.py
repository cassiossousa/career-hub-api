"""Unit tests for the skill service: catalog CRUD + resume derivation."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ExperienceEntry,
)
from job_tracker_api.domain.resumes import ResumeContent, ResumeNotFoundError
from job_tracker_api.domain.skill_groups import (
    DuplicateSkillGroupError,
    SkillGroupInUseError,
    SkillGroupNotFoundError,
)
from job_tracker_api.domain.skills import (
    DuplicateSkillError,
    SkillDraft,
    SkillNotFoundError,
    SkillPatch,
)
from job_tracker_api.domain.validation import ApplicationId, DomainValidationError, SkillId
from job_tracker_api.services.skills import SkillService
from tests.support.fakes import (
    FakeResumeRepository,
    FakeSkillRepository,
    portfolio_basics,
)


def _service() -> tuple[SkillService, FakeSkillRepository, FakeResumeRepository]:
    skills = FakeSkillRepository()
    resumes = FakeResumeRepository()
    return SkillService(skills, resumes), skills, resumes


class TestCrud:
    def test_create_get_list_delete(self) -> None:
        service, skills, _ = _service()
        created = service.create_skill(SkillDraft(name="React", group="frontend"))
        assert created.name == "React"
        assert created.group == "frontend"

        assert service.get_skill(created.id).name == "React"
        listed, total = service.list_skills(group=None, limit=50, offset=0)
        assert total == 1
        assert listed[0].id == created.id

        filtered, filtered_total = service.list_skills(group="backend", limit=50, offset=0)
        assert filtered == []
        assert filtered_total == 0

        service.delete_skill(created.id)
        assert skills.skills == []

    def test_duplicate_name_conflicts_case_insensitive(self) -> None:
        service, _, _ = _service()
        service.create_skill(SkillDraft(name="React", group="frontend"))
        with pytest.raises(DuplicateSkillError):
            service.create_skill(SkillDraft(name="  react ", group="backend"))

    def test_update_renames_and_regroups(self) -> None:
        service, _, _ = _service()
        created = service.create_skill(SkillDraft(name="react", group="frontend"))
        updated = service.update_skill(created.id, SkillPatch(name="React.js", group="backend"))
        assert updated.name == "React.js"
        assert updated.group == "backend"

    def test_skill_requires_existing_group(self) -> None:
        service, _, _ = _service()
        with pytest.raises(DomainValidationError, match="unknown skill group"):
            service.create_skill(SkillDraft(name="react", group="alchemy"))

    def test_update_rejects_unknown_group(self) -> None:
        service, _, _ = _service()
        created = service.create_skill(SkillDraft(name="react", group="frontend"))
        with pytest.raises(DomainValidationError, match="unknown skill group"):
            service.update_skill(created.id, SkillPatch(group="alchemy"))

    def test_update_rejects_name_clash(self) -> None:
        service, _, _ = _service()
        service.create_skill(SkillDraft(name="react", group="frontend"))
        other = service.create_skill(SkillDraft(name="vue", group="frontend"))
        with pytest.raises(DuplicateSkillError):
            service.update_skill(other.id, SkillPatch(name="React"))

    def test_missing_skill_404(self) -> None:
        service, _, _ = _service()
        with pytest.raises(SkillNotFoundError):
            service.get_skill(SkillId(999))
        with pytest.raises(SkillNotFoundError):
            service.delete_skill(SkillId(999))
        with pytest.raises(SkillNotFoundError):
            service.update_skill(SkillId(999), SkillPatch(name="x"))

    def test_labels_roundtrip_via_patch(self) -> None:
        service, _, _ = _service()
        created = service.create_skill(
            SkillDraft(
                name="react",
                group="frontend",
                labels={"en": "React", "pt-BR": "React"},
            )
        )
        assert created.labels == {"en": "React", "pt-BR": "React"}

        updated = service.update_skill(created.id, SkillPatch(labels={"pt-BR": "React.js"}))
        assert updated.labels == {"pt-BR": "React.js"}
        # Absent labels field leaves the map untouched.
        renamed = service.update_skill(created.id, SkillPatch(name="React.js"))
        assert renamed.labels == {"pt-BR": "React.js"}


class TestGroups:
    def test_lists_seeded_groups_with_counts(self) -> None:
        service, _, _ = _service()
        service.create_skill(SkillDraft(name="react", group="frontend"))
        groups = service.list_groups()
        assert [g.name for g in groups][:2] == ["frontend", "backend"]
        assert len(groups) == 6
        by_name = {g.name: g for g in groups}
        assert by_name["frontend"].skill_count == 1
        assert by_name["backend"].skill_count == 0

    def test_create_appends_position_and_normalizes(self) -> None:
        service, _, _ = _service()
        group = service.create_group(" Data-Engineering ")
        assert group.name == "data-engineering"
        assert group.position == 6
        assert group.skill_count == 0

    def test_create_rejects_duplicate(self) -> None:
        service, _, _ = _service()
        with pytest.raises(DuplicateSkillGroupError):
            service.create_group("frontend")

    def test_create_rejects_malformed_name(self) -> None:
        service, _, _ = _service()
        with pytest.raises(DomainValidationError):
            service.create_group("Not A Group")

    def test_rename_cascades_to_skills_and_labels(self) -> None:
        service, skills, _ = _service()
        service.create_skill(SkillDraft(name="react", group="frontend"))
        service.replace_group_labels("frontend", {"en": "Frontend"})

        renamed = service.rename_group("frontend", "ui-engineering")
        assert renamed.name == "ui-engineering"
        assert renamed.skill_count == 1
        assert skills.skills[0].group == "ui-engineering"
        labels = {e.group: e for e in service.list_group_labels()}
        assert labels["ui-engineering"].labels == {"en": "Frontend"}
        assert "frontend" not in labels

    def test_rename_missing_and_duplicate(self) -> None:
        service, _, _ = _service()
        with pytest.raises(SkillGroupNotFoundError):
            service.rename_group("alchemy", "x")
        with pytest.raises(DuplicateSkillGroupError):
            service.rename_group("frontend", "backend")

    def test_rename_same_name_is_noop(self) -> None:
        service, _, _ = _service()
        group = service.rename_group("frontend", " Frontend ")
        assert group.name == "frontend"

    def test_delete_blocked_while_skills_reference_group(self) -> None:
        service, _, _ = _service()
        service.create_skill(SkillDraft(name="react", group="frontend"))
        with pytest.raises(SkillGroupInUseError):
            service.delete_group("frontend")

    def test_delete_removes_empty_group_and_labels(self) -> None:
        service, _, _ = _service()
        service.create_group("alchemy")
        service.replace_group_labels("alchemy", {"en": "Alchemy"})
        service.delete_group("alchemy")
        assert all(g.name != "alchemy" for g in service.list_groups())
        assert "alchemy" not in {e.group for e in service.list_group_labels()}

    def test_delete_missing_group_404(self) -> None:
        service, _, _ = _service()
        with pytest.raises(SkillGroupNotFoundError):
            service.delete_group("alchemy")


class TestGroupLabels:
    def test_lists_every_group_with_empty_defaults(self) -> None:
        service, _, _ = _service()
        entries = service.list_group_labels()
        assert len(entries) == 6
        assert all(dict(entry.labels) == {} for entry in entries)

    def test_replace_upserts_and_merges_with_defaults(self) -> None:
        service, _, _ = _service()
        entry = service.replace_group_labels("frontend", {"en": "Frontend", "pt-BR": "Front-end"})
        assert entry.group == "frontend"
        assert entry.labels == {"en": "Frontend", "pt-BR": "Front-end"}

        entries = {e.group: e for e in service.list_group_labels()}
        assert entries["frontend"].labels == entry.labels
        assert dict(entries["backend"].labels) == {}

        cleared = service.replace_group_labels("frontend", {})
        assert dict(cleared.labels) == {}
        entries = {e.group: e for e in service.list_group_labels()}
        assert dict(entries["frontend"].labels) == {}

    def test_replace_unknown_group_404(self) -> None:
        service, _, _ = _service()
        with pytest.raises(SkillGroupNotFoundError):
            service.replace_group_labels("alchemy", {"en": "x"})


class TestDeriveForApplication:
    def _seed_resume(self, resumes: FakeResumeRepository, application_id: int) -> None:
        content = ResumeContent(
            locale="en",
            summary="s",
            basics=portfolio_basics(),
            experience=(
                ExperienceEntry(
                    company="Acme",
                    role="Engineer",
                    location=None,
                    start="2023-01",
                    end=None,
                    bullets=(ExperienceBullet(text="Built UI", skills=("React",)),),
                ),
            ),
        )
        resumes.upsert_for_application(ApplicationId(application_id), content, submitted=False)

    def test_derives_grouped_section(self) -> None:
        service, skills, resumes = _service()
        skills.add(SkillDraft(name="react", group="frontend"))
        self._seed_resume(resumes, 7)

        result = service.derive_for_application(ApplicationId(7))
        assert len(result.groups) == 1
        assert result.groups[0].category == "frontend"
        assert result.groups[0].items[0].name == "react"
        assert result.groups[0].items[0].evidence[0].text == "Built UI"

    def test_missing_resume_404(self) -> None:
        service, _, _ = _service()
        with pytest.raises(ResumeNotFoundError):
            service.derive_for_application(ApplicationId(42))

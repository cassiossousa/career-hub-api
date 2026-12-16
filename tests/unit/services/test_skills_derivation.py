"""Resume-derived skill section tests (split from test_skills)."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ExperienceEntry,
)
from job_tracker_api.domain.resumes import ResumeContent, ResumeNotFoundError
from job_tracker_api.domain.skills import SkillDraft
from job_tracker_api.domain.validation import ApplicationId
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

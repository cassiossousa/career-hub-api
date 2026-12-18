"""DerivedContent repository decorators populate ``skill_groups`` on read."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ExperienceEntry,
    SkillGroup,
)
from job_tracker_api.domain.resumes import Resume, ResumeContent
from job_tracker_api.domain.skills import TechnicalSkill
from job_tracker_api.domain.validation import ApplicationId, ResumeId, SkillId
from job_tracker_api.infrastructure.derived_content import (
    DerivedPortfolioRepository,
    DerivedResumeRepository,
)
from tests.support.fakes.builders import NOW, portfolio_content, resume_content
from tests.support.fakes.portfolio_repository import FakePortfolioRepository
from tests.support.fakes.resume_repository import FakeResumeRepository
from tests.support.fakes.skill_repository import FakeSkillRepository


def _skill(name: str, group: str, skill_id: int) -> TechnicalSkill:
    return TechnicalSkill(
        id=SkillId(skill_id),
        name=name,
        group=group,
        created_at=NOW,
        updated_at=NOW,
        labels={},
    )


def _skills_repo() -> FakeSkillRepository:
    repo = FakeSkillRepository()
    repo.skills.extend(
        [
            _skill("Python", "backend", 1),
            _skill("FastAPI", "backend", 2),
            _skill("PostgreSQL", "databases", 3),
        ]
    )
    return repo


def _content_with_experience() -> ResumeContent:
    return replace(
        resume_content(),
        experience=(
            ExperienceEntry(
                company="Acme",
                role="Engineer",
                location=None,
                start="2023-01",
                end=None,
                bullets=(ExperienceBullet(text="Built REST APIs in Python and FastAPI"),),
            ),
        ),
    )


def _resume(content: ResumeContent) -> Resume:
    return Resume(
        id=ResumeId(1),
        application_id=ApplicationId(1),
        content=content,
        submitted_at=None,
        created_at=NOW,
        updated_at=NOW,
    )


def test_resume_get_derives_skill_groups() -> None:
    inner = FakeResumeRepository()
    inner.resumes.append(_resume(_content_with_experience()))
    repo = DerivedResumeRepository(inner, _skills_repo())

    resume = repo.get(ResumeId(1))

    assert resume is not None
    groups = resume.content.skill_groups
    assert [(g.category, set(g.items)) for g in groups] == [("backend", {"Python", "FastAPI"})]


def test_resume_get_missing_returns_none() -> None:
    repo = DerivedResumeRepository(FakeResumeRepository(), _skills_repo())
    assert repo.get(ResumeId(99)) is None


def test_resume_upsert_returns_derived_groups() -> None:
    inner = FakeResumeRepository()
    repo = DerivedResumeRepository(inner, _skills_repo())

    resume = repo.upsert_for_application(
        ApplicationId(7), _content_with_experience(), submitted=False
    )

    assert {g.category for g in resume.content.skill_groups} == {"backend"}


def test_resume_list_derives_each_row() -> None:
    inner = FakeResumeRepository()
    inner.resumes.append(_resume(_content_with_experience()))
    inner.resumes.append(_resume(resume_content()))
    repo = DerivedResumeRepository(inner, _skills_repo())

    resumes, total = repo.list(limit=10, offset=0)

    assert total == 2
    assert resumes[0].content.skill_groups != ()
    assert resumes[1].content.skill_groups == ()


def test_portfolio_upsert_derives_per_locale_and_ignores_stored_groups() -> None:
    inner = FakePortfolioRepository()
    repo = DerivedPortfolioRepository(inner, _skills_repo())
    content = replace(
        portfolio_content(),
        experience=(
            ExperienceEntry(
                company="Acme",
                role="Engineer",
                location=None,
                start="2023-01",
                end=None,
                bullets=(ExperienceBullet(text="Shipped Python services on PostgreSQL"),),
            ),
        ),
        skill_groups=(SkillGroup(category="cloud", items=("AWS",)),),
    )

    result = repo.upsert("en", content, None)

    groups = result.documents["en"].skill_groups
    assert {g.category for g in groups} == {"backend", "databases"}
    assert all("AWS" not in g.items for g in groups)


def test_portfolio_get_returns_none_without_document() -> None:
    repo = DerivedPortfolioRepository(FakePortfolioRepository(), _skills_repo())
    assert repo.get() is None


def test_portfolio_get_derives_all_locales() -> None:
    inner = FakePortfolioRepository()
    inner.upsert("en", portfolio_content(), None)
    repo = DerivedPortfolioRepository(inner, _skills_repo())

    result = repo.get()

    assert result is not None
    assert result.documents["en"].skill_groups == ()

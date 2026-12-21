"""Shared builders for match scoring tests."""

from __future__ import annotations

from job_tracker_api.domain.job_documents import (
    JobDraft,
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import (
    JobArea,
    JobLevel,
    JobSource,
)
from job_tracker_api.domain.matching import (
    MatchBaseline,
    MatchBaselineKind,
)
from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ExperienceEntry,
    PortfolioBasics,
    PortfolioContent,
    ProjectEntry,
    SkillGroup,
)
from job_tracker_api.domain.resumes import ResumeContent


def _basics() -> PortfolioBasics:
    return PortfolioBasics(
        full_name="Ada",
        headline="Backend developer",
        subtitle="Builds APIs",
        location="Brazil",
    )


def _candidate() -> PortfolioContent:
    return PortfolioContent(
        basics=_basics(),
        experience=(
            ExperienceEntry(
                company="Acme",
                role="Backend Engineer",
                location=None,
                start="2023-01",
                end=None,
                bullets=(ExperienceBullet(text="Built REST APIs in Python and FastAPI"),),
            ),
        ),
        skill_groups=(
            SkillGroup(
                category="backend",
                items=("Python", "TypeScript", "PostgreSQL"),
            ),
        ),
        projects=(
            ProjectEntry(
                slug="api-service",
                title="API service",
                summary="REST API in Python",
                technologies=("Python", "FastAPI"),
                topics=("backend",),
            ),
        ),
    )


def _resume() -> ResumeContent:
    return ResumeContent(
        locale="en",
        summary="Backend developer focused on Python APIs",
        basics=_basics(),
        experience=(
            ExperienceEntry(
                company="Acme",
                role="Backend Engineer",
                location=None,
                start="2023-01",
                end=None,
                bullets=(ExperienceBullet(text="Built REST APIs in Python"),),
            ),
        ),
        skill_groups=(SkillGroup(category="backend", items=("Python", "PostgreSQL")),),
    )


def _job() -> JobDraft:
    return JobDraft(
        source=JobSource.MANUAL,
        url="https://example.com/job/1",
        title="Senior Backend Developer",
        company="Acme",
        location="Remote",
        area=JobArea.BACKEND,
        level=JobLevel.SENIOR,
        description="We need a backend developer. Stack: Python, FastAPI, PostgreSQL.",
        requirements=(
            Requirement(
                text="Python",
                classification=RequirementClassification.PROVEN,
                weight=8,
            ),
            Requirement(
                text="Kubernetes",
                classification=RequirementClassification.UNPROVEN,
                weight=4,
            ),
        ),
    )


def _job_with_requirement(text: str) -> JobDraft:
    return JobDraft(
        source=JobSource.MANUAL,
        url="https://example.com/job/1",
        title="Backend Developer",
        company="Acme",
        location="Remote",
        area=JobArea.BACKEND,
        level=JobLevel.SENIOR,
        requirements=(
            Requirement(
                text=text,
                classification=RequirementClassification.UNPROVEN,
                weight=5,
            ),
        ),
    )


def _pt_job(
    description: str,
    *,
    title: str = "Vaga",
    requirements: tuple[Requirement, ...] = (),
) -> JobDraft:
    return JobDraft(
        source=JobSource.GUPY,
        url="https://example.com/pt",
        title=title,
        company="Acme",
        location="Remote",
        area=JobArea.BACKEND,
        level=JobLevel.MID,
        description=description,
        requirements=requirements,
    )


BASELINE = MatchBaseline(kind=MatchBaselineKind.RESUME, locale="en")

"""Shared entity builders for service and contract tests (state, not mocks)."""

from __future__ import annotations

from datetime import UTC, datetime

from job_tracker_api.domain.jobs import (
    Job,
    JobArea,
    JobDraft,
    JobFilterResult,
    JobLevel,
    JobSource,
)
from job_tracker_api.domain.portfolio import (
    Portfolio,
    PortfolioBasics,
    PortfolioContent,
    PortfolioFilters,
)
from job_tracker_api.domain.resumes import ResumeContent
from job_tracker_api.domain.validation import JobId, PortfolioId

NOW = datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)


def portfolio_basics() -> PortfolioBasics:
    return PortfolioBasics(
        full_name="Cassio",
        headline="Dev",
        subtitle="Sub",
        username="cassi",
        location="BR",
    )


def portfolio_content() -> PortfolioContent:
    return PortfolioContent(basics=portfolio_basics())


def portfolio(filters: PortfolioFilters | None = None) -> Portfolio:
    return Portfolio(
        id=PortfolioId(1),
        filters=filters or PortfolioFilters(),
        documents={"en": portfolio_content()},
        created_at=NOW,
        updated_at=NOW,
    )


def job(job_id: int = 1) -> Job:
    return Job(
        id=JobId(job_id),
        source=JobSource.MANUAL,
        url=f"https://example.com/j{job_id}",
        title=f"Job {job_id}",
        company="Acme",
        location="Salvador",
        area=JobArea.BACKEND,
        level=JobLevel.JUNIOR,
        external_id=None,
        contract_type=None,
        description="",
        remote=False,
        salary_min=None,
        salary_max=None,
        currency="BRL",
        posted_at=NOW,
        last_seen_at=None,
        closed_at=None,
        requirements=(),
        filter_result=JobFilterResult.UNEVALUATED,
        tags=(),
        created_at=NOW,
    )


def job_draft() -> JobDraft:
    return JobDraft(
        source=JobSource.MANUAL,
        url="https://example.com/new",
        title="New Job",
        company="Acme",
        location="Salvador",
        area=JobArea.BACKEND,
        level=JobLevel.JUNIOR,
    )


def resume_content() -> ResumeContent:
    return ResumeContent(locale="en", summary="Tailored summary", basics=portfolio_basics())

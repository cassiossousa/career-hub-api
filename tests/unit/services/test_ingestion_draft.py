"""Unit tests for the IngestedJob -> JobDraft mapping."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobSource, SalaryPeriod
from job_tracker_api.domain.portfolio_filters import PortfolioFilters
from job_tracker_api.services.ingestion_draft import to_job_draft

_BASE = IngestedJob(
    url="https://example.com/job/1",
    title="Backend Engineer",
    company="Acme",
    location="Salvador, BA",
)


class TestToJobDraftSalary:
    def test_maps_salary_period(self) -> None:
        draft = to_job_draft(
            JobSource.REMOTE,
            replace(
                _BASE,
                salary_min=5000,
                salary_max=8000,
                currency="BRL",
                salary_period=SalaryPeriod.MONTHLY,
            ),
            PortfolioFilters(),
        )
        assert draft.salary_min == 5000
        assert draft.salary_max == 8000
        assert draft.salary_period is SalaryPeriod.MONTHLY

    def test_missing_period_defaults_to_unknown(self) -> None:
        draft = to_job_draft(
            JobSource.REMOTE,
            replace(_BASE, salary_min=5000, salary_max=8000),
            PortfolioFilters(),
        )
        assert draft.salary_period is SalaryPeriod.UNKNOWN
        assert draft.currency == "BRL"

"""Unit tests for the IngestedJob -> JobDraft mapping."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobSource, SalaryPeriod
from job_tracker_api.domain.portfolio_filters import PortfolioFilters
from job_tracker_api.domain.requirement_emphasis import EMPHASIS_WEIGHT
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


class TestEmphasisRequirements:
    def test_emphasized_terms_become_emphasis_weight_requirements(self) -> None:
        draft = to_job_draft(
            JobSource.GUPY,
            replace(_BASE, emphasized=("Kubernetes", "Terraform")),
            PortfolioFilters(),
        )
        weights = {r.text: r.weight for r in draft.requirements}
        assert weights == {"Kubernetes": EMPHASIS_WEIGHT, "Terraform": EMPHASIS_WEIGHT}

    def test_emphasis_dedupes_against_extracted_requirements(self) -> None:
        draft = to_job_draft(
            JobSource.GUPY,
            replace(
                _BASE,
                description="Requisitos\n- **Python 3.11+**\n- FastAPI\n",
                emphasized=("Python 3.11+",),
            ),
            PortfolioFilters(),
        )
        texts = [r.text for r in draft.requirements]
        assert texts.count("Python 3.11+") == 1
        python = next(r for r in draft.requirements if r.text == "Python 3.11+")
        assert python.weight == EMPHASIS_WEIGHT

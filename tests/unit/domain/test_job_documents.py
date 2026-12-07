"""JobDraft/JobPatch salary_period tests."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain import jobs as job_domain


def _base_draft() -> job_domain.JobDraft:
    return job_domain.JobDraft(
        source=job_domain.JobSource.MANUAL,
        url="https://example.com/job/1",
        title="Backend Dev",
        company="Acme",
        location="Salvador",
        area=job_domain.JobArea.BACKEND,
        level=job_domain.JobLevel.JUNIOR,
    )


class TestSalaryPeriod:
    def test_draft_defaults_to_unknown(self) -> None:
        assert _base_draft().salary_period is job_domain.SalaryPeriod.UNKNOWN

    def test_draft_accepts_period(self) -> None:
        draft = replace(_base_draft(), salary_period=job_domain.SalaryPeriod.MONTHLY)
        assert draft.salary_period is job_domain.SalaryPeriod.MONTHLY

    def test_patch_accepts_period(self) -> None:
        patch = job_domain.JobPatch(salary_period=job_domain.SalaryPeriod.HOURLY)
        assert patch.salary_period is job_domain.SalaryPeriod.HOURLY

    def test_patch_leaves_period_unset(self) -> None:
        assert job_domain.JobPatch().salary_period is None

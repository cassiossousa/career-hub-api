"""JobDraft/JobPatch salary_period tests."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta, tzinfo

import pytest

from job_tracker_api.domain import job_types
from job_tracker_api.domain import jobs as job_domain
from job_tracker_api.domain import validation as val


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


class TestJobDraftSalaryAndDates:
    def test_salary_upper_bound_boundary(self) -> None:
        max_val = 2_147_483_647
        draft = replace(_base_draft(), salary_min=max_val, salary_max=max_val)
        assert draft.salary_min == max_val
        with pytest.raises(val.DomainValidationError, match="must not exceed"):
            replace(_base_draft(), salary_min=max_val + 1)
        with pytest.raises(val.DomainValidationError, match="must not exceed"):
            replace(_base_draft(), salary_max=max_val + 1)

    def test_equal_salary_bounds_allowed(self) -> None:
        draft = replace(_base_draft(), salary_min=100, salary_max=100)
        assert draft.salary_min == draft.salary_max == 100

    def test_currency_edges(self) -> None:
        assert replace(_base_draft(), currency=" usd ").currency == "USD"
        with pytest.raises(
            val.DomainValidationError, match=r"^currency must be at most 3 characters$"
        ):
            replace(_base_draft(), currency="EURO")
        for bad in ("U$D", "U1D"):
            with pytest.raises(
                val.DomainValidationError, match=r"^currency must be a 3-letter code$"
            ):
                replace(_base_draft(), currency=bad)

    def test_posted_at_rejects_future(self) -> None:
        future = datetime.now(UTC) + timedelta(days=1)
        with pytest.raises(val.DomainValidationError, match="must not be in the future"):
            replace(_base_draft(), posted_at=future)
        past = datetime.now(UTC) - timedelta(days=1)
        assert replace(_base_draft(), posted_at=past).posted_at == past

    def test_patch_posted_at_rejects_future(self) -> None:
        future = datetime.now(UTC) + timedelta(days=1)
        with pytest.raises(val.DomainValidationError, match="must not be in the future"):
            replace(job_domain.JobPatch(), posted_at=future)

    def test_enum_fields_coerce_strings_at_runtime(self) -> None:
        draft = _base_draft()
        object.__setattr__(draft, "source", "manual")
        object.__setattr__(draft, "area", "backend")
        object.__setattr__(draft, "level", "senior")
        object.__setattr__(draft, "salary_period", None)
        job_domain.JobDraft.__post_init__(draft)
        assert draft.source is job_domain.JobSource.MANUAL
        assert draft.area is job_domain.JobArea.BACKEND
        assert draft.level is job_domain.JobLevel.SENIOR
        assert draft.salary_period is job_domain.SalaryPeriod.UNKNOWN

    def test_enum_fields_reject_unknown_strings(self) -> None:
        draft = _base_draft()
        object.__setattr__(draft, "area", "bogus-area")
        with pytest.raises(ValueError, match="bogus-area"):
            job_domain.JobDraft.__post_init__(draft)

    def test_zero_salary_allowed(self) -> None:
        draft = replace(_base_draft(), salary_min=0, salary_max=0)
        assert draft.salary_min == 0

    def test_salary_error_messages_name_the_field(self) -> None:
        with pytest.raises(val.DomainValidationError, match=r"^salary_min must be non-negative$"):
            replace(_base_draft(), salary_min=-1)
        with pytest.raises(val.DomainValidationError, match=r"^salary_max must be non-negative$"):
            replace(_base_draft(), salary_max=-1)
        with pytest.raises(
            val.DomainValidationError, match=r"^salary_min must not exceed salary_max$"
        ):
            replace(_base_draft(), salary_min=200, salary_max=100)
        with pytest.raises(
            val.DomainValidationError, match=r"^salary_min must not exceed 2147483647$"
        ):
            replace(_base_draft(), salary_min=2_147_483_648)
        with pytest.raises(
            val.DomainValidationError, match=r"^salary_max must not exceed 2147483647$"
        ):
            replace(_base_draft(), salary_max=2_147_483_648)

    def test_currency_error_messages_name_the_field(self) -> None:
        with pytest.raises(val.DomainValidationError, match=r"^currency is required$"):
            replace(_base_draft(), currency="")
        with pytest.raises(
            val.DomainValidationError, match=r"^currency must be at most 3 characters$"
        ):
            replace(_base_draft(), currency="USDD")

    def test_naive_posted_at_message_names_field(self) -> None:
        with pytest.raises(val.DomainValidationError, match=r"^posted_at must be timezone-aware$"):
            replace(
                _base_draft(),
                posted_at=datetime(2026, 1, 1, tzinfo=UTC).replace(tzinfo=None),
            )

    def test_posted_at_equal_to_now_allowed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        class _FixedDateTime(datetime):
            @classmethod
            def now(cls, tz: tzinfo | None = None) -> _FixedDateTime:
                return cls(2026, 6, 1, tzinfo=tz or UTC)

        fixed = _FixedDateTime.now(UTC)
        monkeypatch.setattr(job_types, "datetime", _FixedDateTime)
        assert replace(_base_draft(), posted_at=fixed).posted_at == fixed

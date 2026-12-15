"""Unit tests for salary period/FX normalization helpers."""

from __future__ import annotations

from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.domain.salary_norm import (
    format_salary_expectation,
    from_annual,
    to_annual,
)


class TestPeriodConversion:
    def test_annualize_and_back(self) -> None:
        assert to_annual(1000, SalaryPeriod.MONTHLY) == 12000
        assert to_annual(50, SalaryPeriod.HOURLY) == 104000
        assert to_annual(5000, SalaryPeriod.ANNUAL) == 5000
        assert to_annual(5000, SalaryPeriod.UNKNOWN) is None
        assert from_annual(12000, SalaryPeriod.MONTHLY) == 1000
        assert from_annual(12000, SalaryPeriod.UNKNOWN) is None


class TestFormatting:
    def test_brl_symbol(self) -> None:
        assert (
            format_salary_expectation(12000, currency="BRL", period=SalaryPeriod.MONTHLY)
            == "R$ 12.000"
        )

    def test_usd_symbol(self) -> None:
        assert (
            format_salary_expectation(120000, currency="USD", period=SalaryPeriod.ANNUAL)
            == "US$ 120,000"
        )

    def test_plain_style(self) -> None:
        assert (
            format_salary_expectation(
                12000, currency="BRL", period=SalaryPeriod.MONTHLY, style="plain"
            )
            == "12000"
        )

"""Unit tests for salary period/FX normalization helpers."""

from __future__ import annotations

from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.domain.salary_norm import format_salary_expectation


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

    def test_unknown_currency_uses_code_as_symbol(self) -> None:
        assert (
            format_salary_expectation(1000, currency="JPY", period=SalaryPeriod.ANNUAL)
            == "JPY 1,000"
        )

    def test_lowercase_currency_is_uppercased(self) -> None:
        assert (
            format_salary_expectation(5000, currency="brl", period=SalaryPeriod.MONTHLY)
            == "R$ 5.000"
        )

    def test_plain_style(self) -> None:
        assert (
            format_salary_expectation(
                12000, currency="BRL", period=SalaryPeriod.MONTHLY, style="plain"
            )
            == "12000"
        )

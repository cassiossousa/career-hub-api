"""Unit tests for salary period/FX normalization helpers."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.salary_norm import (
    format_salary_expectation,
    from_annual,
    normalize_midpoint,
    to_annual,
)
from tests.support.fakes.builders import job


def _peer(
    job_id: int,
    low: int,
    high: int,
    *,
    currency: str = "BRL",
    period: SalaryPeriod = SalaryPeriod.MONTHLY,
) -> Job:
    return replace(
        job(job_id),
        salary_min=low,
        salary_max=high,
        currency=currency,
        salary_period=period,
    )


class TestPeriodConversion:
    def test_annualize_and_back(self) -> None:
        assert to_annual(1000, SalaryPeriod.MONTHLY) == 12000
        assert to_annual(50, SalaryPeriod.HOURLY) == 104000
        assert to_annual(5000, SalaryPeriod.ANNUAL) == 5000
        assert to_annual(5000, SalaryPeriod.UNKNOWN) is None
        assert from_annual(12000, SalaryPeriod.MONTHLY) == 1000
        assert from_annual(12000, SalaryPeriod.UNKNOWN) is None


class TestNormalizeMidpoint:
    def test_same_currency_period_passthrough(self) -> None:
        peer = _peer(2, 1000, 3000)
        assert (
            normalize_midpoint(peer, currency="BRL", period=SalaryPeriod.MONTHLY, fx_rates=None)
            == 2000
        )

    def test_cross_period_monthly_to_annual(self) -> None:
        peer = _peer(2, 1000, 3000)
        assert (
            normalize_midpoint(peer, currency="BRL", period=SalaryPeriod.ANNUAL, fx_rates=None)
            == 24000
        )

    def test_cross_currency_uses_fx(self) -> None:
        peer = _peer(2, 1000, 3000, currency="USD", period=SalaryPeriod.ANNUAL)
        assert (
            normalize_midpoint(
                peer,
                currency="BRL",
                period=SalaryPeriod.ANNUAL,
                fx_rates={"USD": 5.0},
            )
            == 10000
        )

    def test_missing_fx_excludes(self) -> None:
        peer = _peer(2, 1000, 3000, currency="USD")
        assert (
            normalize_midpoint(peer, currency="BRL", period=SalaryPeriod.MONTHLY, fx_rates={})
            is None
        )

    def test_unknown_period_excludes(self) -> None:
        peer = _peer(2, 1000, 3000, period=SalaryPeriod.UNKNOWN)
        assert (
            normalize_midpoint(peer, currency="BRL", period=SalaryPeriod.MONTHLY, fx_rates=None)
            is None
        )

    def test_missing_salary_excludes(self) -> None:
        peer = replace(_peer(2, 1000, 3000), salary_min=None)
        assert (
            normalize_midpoint(peer, currency="BRL", period=SalaryPeriod.MONTHLY, fx_rates=None)
            is None
        )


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

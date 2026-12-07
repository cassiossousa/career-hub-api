"""Unit tests for salary-string parsing (infrastructure/ingestion_salary)."""

from __future__ import annotations

from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.infrastructure.ingestion_salary import _salary_text


def test_brl_range_with_thousands_separator() -> None:
    assert _salary_text("R$ 5.000 - R$ 8.000") == (5000, 8000, "BRL")


def test_usd_k_suffix_range() -> None:
    assert _salary_text("$50K-$70K") == (50000, 70000, "USD")


def test_single_amount_repeats_as_min_and_max() -> None:
    assert _salary_text("R$ 12.000") == (12000, 12000, "BRL")


def test_no_amounts_keeps_currency_hint() -> None:
    assert _salary_text("Salary competitive, paid in R$") == (None, None, "BRL")


def test_plain_text_yields_nothing() -> None:
    assert _salary_text("competitive salary") == (None, None, None)
    assert _salary_text("") == (None, None, None)


def test_parse_salary_detects_annual_period() -> None:
    from job_tracker_api.infrastructure.ingestion_salary import parse_salary_from_text

    assert parse_salary_from_text("$120K-$150K per year") == (
        120000,
        150000,
        "USD",
        SalaryPeriod.ANNUAL,
    )
    assert parse_salary_from_text("R$ 60.000 - R$ 80.000 por ano")[3] == (SalaryPeriod.ANNUAL)


def test_parse_salary_detects_monthly_period() -> None:
    from job_tracker_api.infrastructure.ingestion_salary import parse_salary_from_text

    assert parse_salary_from_text("R$ 5.000 - R$ 8.000 mensal")[3] == (SalaryPeriod.MONTHLY)
    assert parse_salary_from_text("USD 4000-6000 per month")[3] == SalaryPeriod.MONTHLY


def test_parse_salary_detects_hourly_period() -> None:
    from job_tracker_api.infrastructure.ingestion_salary import parse_salary_from_text

    assert parse_salary_from_text("$50-$70 per hour")[3] == SalaryPeriod.HOURLY
    assert parse_salary_from_text("US$ 60/hora")[3] == SalaryPeriod.HOURLY


def test_parse_salary_period_defaults_and_honesty() -> None:
    from job_tracker_api.infrastructure.ingestion_salary import parse_salary_from_text

    # No period marker: caller default applies only when asked.
    assert parse_salary_from_text("$50K-$70K") == (
        50000,
        70000,
        "USD",
        None,
    )
    assert (
        parse_salary_from_text("$50K-$70K", default_period=SalaryPeriod.ANNUAL)[3]
        == SalaryPeriod.ANNUAL
    )
    # Empty text still returns the defaults.
    assert parse_salary_from_text("") == (None, None, None, None)


def test_parse_salary_uses_default_currency() -> None:
    from job_tracker_api.infrastructure.ingestion_salary import parse_salary_from_text

    assert parse_salary_from_text("5.000 - 8.000", default_currency="BRL") == (
        5000,
        8000,
        "BRL",
        None,
    )

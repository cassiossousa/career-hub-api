"""Unit tests for salary-string parsing (infrastructure/ingestion_salary)."""

from __future__ import annotations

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

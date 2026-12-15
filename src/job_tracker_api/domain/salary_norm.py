"""Salary unit normalization: period annualization and FX conversion.

Pure helpers shared by the benchmark service. ``fx_rates`` maps a currency
code to the multiplier that converts one unit of that currency into the
target currency (``1 unit * fx_rates[ccy] = target units``); a missing or
``None`` rate means the figure cannot be compared and is excluded.
"""

from __future__ import annotations

from typing import Literal, Protocol

from job_tracker_api.domain.job_types import SalaryPeriod

__all__ = [
    "FxRateProvider",
    "format_salary_expectation",
    "from_annual",
    "to_annual",
]

# Annualization factors: hourly assumes 40h/week x 52 weeks = 2080h/year.
_PERIOD_TO_ANNUAL: dict[SalaryPeriod, int | None] = {
    SalaryPeriod.ANNUAL: 1,
    SalaryPeriod.MONTHLY: 12,
    SalaryPeriod.HOURLY: 2080,
    SalaryPeriod.UNKNOWN: None,
}

_CURRENCY_SYMBOLS = {"BRL": "R$", "USD": "US$", "EUR": "€"}


class FxRateProvider(Protocol):
    """Spot FX rates; implemented in infrastructure, injected into services."""

    def rate(self, from_currency: str, to_currency: str) -> float | None:
        """Units of ``to_currency`` per 1 unit of ``from_currency``; None if unknown."""
        ...


def to_annual(value: int, period: SalaryPeriod) -> int | None:
    """Convert a salary figure to its annual equivalent; ``None`` if unknown."""
    factor = _PERIOD_TO_ANNUAL.get(period)
    return None if factor is None else value * factor


def from_annual(value: int, period: SalaryPeriod) -> int | None:
    """Convert an annual figure to ``period``; ``None`` when not convertible."""
    factor = _PERIOD_TO_ANNUAL.get(period)
    if factor is None or factor == 0:
        return None
    return round(value / factor)


def _group_thousands(value: int, currency: str) -> str:
    """Group digits: Brazilian convention for BRL, comma grouping elsewhere."""
    if currency == "BRL":
        digits = str(value)
        groups: list[str] = []
        while digits:
            groups.append(digits[-3:])
            digits = digits[:-3]
        return ".".join(reversed(groups))
    return f"{value:,}"


def format_salary_expectation(
    value: int,
    *,
    currency: str,
    period: SalaryPeriod,
    style: Literal["symbol", "plain"] = "symbol",
) -> str:
    """Format one salary figure: ``"R$ 12.000"`` or bare int for ``plain``."""
    if style == "plain":
        return str(value)
    symbol = _CURRENCY_SYMBOLS.get(currency.upper(), currency.upper())
    return f"{symbol} {_group_thousands(value, currency.upper())}"

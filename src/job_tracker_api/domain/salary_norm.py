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
]

_CURRENCY_SYMBOLS = {"BRL": "R$", "USD": "US$", "EUR": "€"}


class FxRateProvider(Protocol):
    """Spot FX rates; implemented in infrastructure, injected into services."""

    def rate(self, from_currency: str, to_currency: str) -> float | None:
        """Units of ``to_currency`` per 1 unit of ``from_currency``; None if unknown."""
        ...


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

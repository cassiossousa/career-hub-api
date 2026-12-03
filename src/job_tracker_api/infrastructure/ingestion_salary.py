"""Salary-string parsing shared by ingestion board parsers.

``"R$ 5.000 - R$ 8.000"`` / ``"$50K-$70K"`` -> (min, max, currency);
handles BRL (``R$``) and USD (``$``) markers plus ``k``/``K`` suffixes.
"""

from __future__ import annotations

import re

from job_tracker_api.infrastructure.ingestion_parsers import normalize_mixed_separators

_AMOUNT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*([kK])?")


def _amount_token(raw: str) -> tuple[str, int] | None:
    token = raw.strip().replace("R$", "").replace("US$", "").replace("$", "").strip()
    if not token:
        return None
    multiplier = 1
    if token[-1] in "kK":
        multiplier = 1000
        token = token[:-1]
    return token.replace(" ", ""), multiplier


def _amount_value(token: str, multiplier: int) -> int | None:
    if not re.fullmatch(r"\d[\d.,]*", token):
        return None
    normalized = normalize_mixed_separators(token)
    if normalized is None:
        normalized = _fallback_normalize(token)
    try:
        value = float(normalized) * multiplier
    except ValueError:
        return None
    return int(value) if value > 0 else None


def _amount(raw: str) -> int | None:
    """``"5.000"``/``"5,000"``/``"50K"``/``"6878.65"`` -> integer amount."""
    parsed = _amount_token(raw)
    if parsed is None:
        return None
    token, multiplier = parsed
    return _amount_value(token, multiplier)


def _fallback_normalize(token: str) -> str:
    last_dot = token.rfind(".")
    last_comma = token.rfind(",")
    if last_comma != -1:
        # Lone comma: thousands when followed by exactly 3 digits, else decimal.
        frac = len(token) - last_comma - 1
        return token.replace(",", "") if frac == 3 else token.replace(",", ".")
    if last_dot != -1:
        frac = len(token) - last_dot - 1
        return token.replace(".", "") if frac == 3 else token
    return token


def _salary_currency(text: str) -> str | None:
    if "R$" in text:
        return "BRL"
    if "$" in text:
        return "USD"
    return None


def _salary_amounts(text: str) -> list[int]:
    return [
        amount
        for match in _AMOUNT_RE.finditer(text)
        if (amount := _amount(match.group(0))) is not None
    ]


def _salary_text(text: str) -> tuple[int | None, int | None, str | None]:
    """Parse ``"R$ 5.000 - R$ 8.000"`` / ``"$50K-$70K"`` salary strings."""
    if not text:
        return None, None, None
    currency = _salary_currency(text)
    amounts = _salary_amounts(text)
    if not amounts:
        return None, None, currency
    low, high = min(amounts), max(amounts)
    return (low, low if len(amounts) == 1 else high, currency)

"""Salary-string parsing shared by ingestion board parsers.

``"R$ 5.000 - R$ 8.000"`` / ``"$50K-$70K"`` -> (min, max, currency);
handles BRL (``R$``) and USD (``$``) markers plus ``k``/``K`` suffixes.
"""

from __future__ import annotations

import re

from job_tracker_api.domain.job_types import SalaryPeriod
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


_ANNUAL_RE = re.compile(
    r"(?:/\s*(?:yr|year|annum)\b|per\s+year\b|annually\b|a\s+year\b|p\.?\s*a\.?\b"
    r"|por\s+ano\b|ao\s+ano\b|anual\b)",
    re.IGNORECASE,
)
_MONTHLY_RE = re.compile(
    r"(?:/\s*(?:mo|month)\b|per\s+month\b|monthly\b|mensal\b|por\s+m[eê]s\b|ao\s+m[eê]s\b)",
    re.IGNORECASE,
)
_HOURLY_RE = re.compile(
    r"(?:/\s*(?:hr|hour|h)\b|per\s+hour\b|hourly\b|por\s+hora\b|/h\b|hora\b)",
    re.IGNORECASE,
)


def _salary_period(text: str) -> SalaryPeriod | None:
    """Detect the pay cadence stated near/around the salary text."""
    for pattern, period in (
        (_ANNUAL_RE, SalaryPeriod.ANNUAL),
        (_MONTHLY_RE, SalaryPeriod.MONTHLY),
        (_HOURLY_RE, SalaryPeriod.HOURLY),
    ):
        if pattern.search(text):
            return period
    return None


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


_CURRENCY_MARKER_RE = re.compile(r"R\$|US\$|\$|€|\b(?:BRL|USD|EUR)\b")


def _salary_snippet(text: str, *, window: int = 80) -> str:
    """Window of text around the first currency marker, for safe parsing.

    Scanning a whole job description for bare numbers produces garbage
    (dates, headcounts); anchoring on ``R$``/``$``/``USD`` keeps only the
    digits that plausibly belong to a salary mention.
    """
    match = _CURRENCY_MARKER_RE.search(text)
    if match is None:
        return ""
    start = max(0, match.start() - window)
    end = min(len(text), match.end() + window)
    return text[start:end]


def parse_salary_from_text(
    text: str,
    *,
    default_currency: str | None = None,
    default_period: SalaryPeriod | None = None,
) -> tuple[int | None, int | None, str | None, SalaryPeriod | None]:
    """Parse salary amounts, currency marker, and pay cadence from free text.

    Returns ``(salary_min, salary_max, currency, period)``. ``period`` is the
    detected cadence or ``default_period`` when the text states none; callers
    should pass ``None`` to keep it honest rather than guessing.
    """
    if not text:
        return None, None, default_currency, default_period
    currency = _salary_currency(text) or default_currency
    amounts = _salary_amounts(text)
    period = _salary_period(text) or default_period
    if not amounts:
        return None, None, currency, period
    low, high = min(amounts), max(amounts)
    return (low, low if len(amounts) == 1 else high, currency, period)

"""Spot FX rates via the free open.er-api.com feed (daily ECB-style rates).

No API key; rates refresh once per day upstream. Used only to normalize
salary benchmarks across currencies — a missing/failed rate excludes that
peer rather than fabricating a conversion.
"""

from __future__ import annotations

import httpx

_RATES_URL = "https://open.er-api.com/v6/latest/{base}"
_TIMEOUT_SECONDS = 5.0


class OpenErApiFxRateProvider:
    """``FxRateProvider`` backed by open.er-api.com; caches per base currency."""

    def __init__(self, *, transport: httpx.BaseTransport | None = None) -> None:
        self._client = httpx.Client(timeout=_TIMEOUT_SECONDS, transport=transport)
        self._cache: dict[str, dict[str, float]] = {}

    def rate(self, from_currency: str, to_currency: str) -> float | None:
        base = from_currency.upper()
        quote = to_currency.upper()
        if base == quote:
            return 1.0
        rates = self._rates(base)
        if rates is None:
            return None
        value = rates.get(quote)
        return float(value) if isinstance(value, (int, float)) and value > 0 else None

    def _rates(self, base: str) -> dict[str, float] | None:
        if base in self._cache:
            return self._cache[base]
        rates = self._fetch_rates(base)
        if rates is None:
            return None
        self._cache[base] = rates
        return rates

    def _fetch_rates(self, base: str) -> dict[str, float] | None:
        try:
            response = self._client.get(_RATES_URL.format(base=base))
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError):
            return None
        return _parse_rates(payload)


def _parse_rates(payload: object) -> dict[str, float] | None:
    """Extract the ``rates`` map from an open.er-api.com payload."""
    if not isinstance(payload, dict) or payload.get("result") != "success":
        return None
    raw = payload.get("rates")
    if not isinstance(raw, dict):
        return None
    return {
        str(code).upper(): float(value)
        for code, value in raw.items()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    }

"""Unit tests for the open.er-api.com FX rate provider (MockTransport, no sockets)."""

from __future__ import annotations

import httpx

from job_tracker_api.infrastructure.fx_rates import OpenErApiFxRateProvider


def _provider(handler: httpx.MockTransport) -> OpenErApiFxRateProvider:
    return OpenErApiFxRateProvider(transport=handler)


def _rates_payload(rates: dict[str, float]) -> httpx.Response:
    return httpx.Response(200, json={"result": "success", "rates": rates})


class TestRateLookup:
    def test_same_currency_is_one(self) -> None:
        provider = _provider(httpx.MockTransport(lambda r: httpx.Response(500)))
        assert provider.rate("USD", "usd") == 1.0

    def test_returns_quote_rate(self) -> None:
        transport = httpx.MockTransport(lambda r: _rates_payload({"BRL": 5.0, "EUR": 0.9}))
        provider = _provider(transport)
        assert provider.rate("USD", "BRL") == 5.0
        assert provider.rate("USD", "EUR") == 0.9

    def test_unknown_quote_returns_none(self) -> None:
        transport = httpx.MockTransport(lambda r: _rates_payload({"BRL": 5.0}))
        provider = _provider(transport)
        assert provider.rate("USD", "JPY") is None

    def test_caches_per_base_currency(self) -> None:
        calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(str(request.url))
            return _rates_payload({"BRL": 5.0})

        provider = _provider(httpx.MockTransport(handler))
        assert provider.rate("USD", "BRL") == 5.0
        assert provider.rate("USD", "EUR") is None
        assert provider.rate("USD", "BRL") == 5.0
        assert len(calls) == 1


class TestFailureModes:
    def test_http_error_returns_none(self) -> None:
        transport = httpx.MockTransport(lambda r: httpx.Response(503))
        provider = _provider(transport)
        assert provider.rate("USD", "BRL") is None

    def test_non_success_result_returns_none(self) -> None:
        transport = httpx.MockTransport(
            lambda r: httpx.Response(200, json={"result": "error", "rates": {}})
        )
        provider = _provider(transport)
        assert provider.rate("USD", "BRL") is None

    def test_malformed_payload_returns_none(self) -> None:
        transport = httpx.MockTransport(lambda r: httpx.Response(200, content=b"not-json"))
        provider = _provider(transport)
        assert provider.rate("USD", "BRL") is None

    def test_non_positive_rate_filtered(self) -> None:
        transport = httpx.MockTransport(lambda r: _rates_payload({"BRL": 0.0, "EUR": -1.0}))
        provider = _provider(transport)
        assert provider.rate("USD", "BRL") is None
        assert provider.rate("USD", "EUR") is None

    def test_failure_is_not_cached(self) -> None:
        responses = iter(
            [
                httpx.Response(503),
                _rates_payload({"BRL": 5.0}),
            ]
        )
        provider = _provider(httpx.MockTransport(lambda r: next(responses)))
        assert provider.rate("USD", "BRL") is None
        assert provider.rate("USD", "BRL") == 5.0

"""HttpAtsGateway dispatch tests via MockTransport (no sockets)."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator

import httpx
import pytest

from job_tracker_api.domain.apply_forms import ApplyProvider
from job_tracker_api.domain.apply_runs import AtsUnsupportedError
from job_tracker_api.infrastructure.ats.gateway import HttpAtsGateway
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient

JOB_URL = "https://boards.greenhouse.io/acme/jobs/12345"
WORKABLE_URL = "https://apply.workable.com/acme/j/81B46579FE/apply/"
LEVER_URL = "https://jobs.lever.co/acme/44bb4814-7712-4d02-868a-733a5f82e3db"


@contextlib.contextmanager
def _client_ctx(
    responses: list[httpx.Response],
) -> Iterator[tuple[PoliteHttpClient, list[httpx.Request]]]:
    calls: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return responses.pop(0)

    client = PoliteHttpClient(
        min_interval_seconds=0,
        sleep=lambda _s: None,
        transport=httpx.MockTransport(handle),
    )
    try:
        yield client, calls
    finally:
        client.close()


class TestGatewayDispatch:
    """HttpAtsGateway routes providers and refuses unsupported ones."""

    def test_gateway_has_no_submit(self) -> None:
        """Failsafe: no code path may post an application to an ATS."""
        gateway = HttpAtsGateway(
            PoliteHttpClient(
                min_interval_seconds=0,
                sleep=lambda _s: None,
                transport=httpx.MockTransport(lambda _r: httpx.Response(404)),
            )
        )
        assert not hasattr(gateway, "submit")

    def test_greenhouse_routes_to_adapter(self) -> None:
        with _client_ctx([httpx.Response(200, json={"questions": []})]) as (client, calls):
            inspection = HttpAtsGateway(client).inspect(ApplyProvider.GREENHOUSE, JOB_URL)
        assert inspection.fields == ()
        assert any("boards-api" in str(c.url) for c in calls)

    def test_unsupported_provider_raises(self) -> None:
        gateway = HttpAtsGateway(
            PoliteHttpClient(
                min_interval_seconds=0,
                sleep=lambda _s: None,
                transport=httpx.MockTransport(lambda _r: httpx.Response(404)),
            )
        )
        for provider in (
            ApplyProvider.ASHBY,
            ApplyProvider.SMARTRECRUITERS,
            ApplyProvider.GENERIC,
            ApplyProvider.UNKNOWN,
        ):
            with pytest.raises(AtsUnsupportedError, match="not supported"):
                gateway.inspect(provider, "https://example.com/job/1")
        # There is deliberately no gateway.submit — applications are
        # submitted manually (ADR 0032).

    def test_workable_inspect_routes_to_adapter(self) -> None:
        with _client_ctx([httpx.Response(200, json=[])]) as (client, calls):
            inspection = HttpAtsGateway(client).inspect(ApplyProvider.WORKABLE, WORKABLE_URL)
        assert inspection.fields == ()
        assert any("/api/v1/jobs/81B46579FE/form" in str(c.url) for c in calls)

    def test_lever_inspect_routes_to_adapter(self) -> None:
        with _client_ctx([httpx.Response(200, text="<html></html>")]) as (client, calls):
            inspection = HttpAtsGateway(client).inspect(ApplyProvider.LEVER, LEVER_URL)
        assert inspection.fields == ()
        assert any(str(c.url).endswith("/apply") for c in calls)

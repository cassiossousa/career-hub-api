"""Integration tests: offers against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import QueryCounter
from tests.integration.payloads import PORTFOLIO_PAYLOAD, create_job

pytestmark = pytest.mark.integration


class TestOffers:
    def test_offer_lifecycle(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        integration_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        job = create_job(integration_client, auth_headers)
        app = integration_client.post(
            "/api/applications", json={"jobId": job["id"]}, headers=auth_headers
        ).json()

        created = integration_client.post(
            f"/api/applications/{app['id']}/offers",
            json={
                "currency": "brl",
                "salaryMin": 100_000,
                "salaryMax": 140_000,
                "benefitsNotes": "health + bonus",
            },
            headers=auth_headers,
        )
        assert created.status_code == 201, created.text
        offer = created.json()
        assert offer["status"] == "received"
        assert offer["currency"] == "BRL"

        query_counter.count = 0
        listed = integration_client.get(
            f"/api/applications/{app['id']}/offers", headers=auth_headers
        )
        assert listed.status_code == 200
        assert listed.json()["total"] == 1
        assert query_counter.count <= 3

        accepted = integration_client.patch(
            f"/api/offers/{offer['id']}",
            json={"status": "accepted"},
            headers=auth_headers,
        )
        assert accepted.status_code == 200

        second = integration_client.post(
            f"/api/applications/{app['id']}/offers",
            json={"currency": "USD", "salaryMin": 50_000},
            headers=auth_headers,
        ).json()
        conflict = integration_client.patch(
            f"/api/offers/{second['id']}", json={"status": "accepted"}, headers=auth_headers
        )
        assert conflict.status_code == 409

        comparison = integration_client.get(
            "/api/offers", params={"status": "accepted"}, headers=auth_headers
        )
        assert comparison.json()["total"] == 1

        deleted = integration_client.delete(f"/api/offers/{offer['id']}", headers=auth_headers)
        assert deleted.status_code == 204

"""Contract tests for offers."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD


def _create_application(api_client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    job = api_client.post("/api/jobs", json=JOB_PAYLOAD, headers=auth_headers).json()
    response = api_client.post("/api/applications", json={"jobId": job["id"]}, headers=auth_headers)
    app: dict[str, object] = response.json()
    return app


class TestOffers:
    def test_crud_and_single_accept(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _create_application(api_client, auth_headers)
        app_id = app["id"]

        created = api_client.post(
            f"/api/applications/{app_id}/offers",
            json={
                "currency": "brl",
                "salaryMin": 120_000,
                "salaryMax": 150_000,
                "equityNotes": "0.1% vesting 4y",
                "status": "negotiating",
            },
            headers=auth_headers,
        )
        assert created.status_code == 201, created.text
        offer = created.json()
        assert offer["currency"] == "BRL"
        assert offer["status"] == "negotiating"

        second = api_client.post(
            f"/api/applications/{app_id}/offers",
            json={"currency": "USD", "salaryMin": 80_000},
            headers=auth_headers,
        )
        assert second.status_code == 201

        # Accept the first; then accepting the second must 409.
        accepted = api_client.patch(
            f"/api/offers/{offer['id']}",
            json={"status": "accepted", "decidedAt": "2026-03-01T12:00:00Z"},
            headers=auth_headers,
        )
        assert accepted.status_code == 200
        assert accepted.json()["decidedAt"] == "2026-03-01T12:00:00Z"

        conflict = api_client.patch(
            f"/api/offers/{second.json()['id']}",
            json={"status": "accepted"},
            headers=auth_headers,
        )
        assert conflict.status_code == 409

        listed = api_client.get(f"/api/applications/{app_id}/offers", headers=auth_headers)
        assert listed.json()["total"] == 2

        all_offers = api_client.get(
            "/api/offers", params={"status": "accepted"}, headers=auth_headers
        )
        assert all_offers.json()["total"] == 1

        patched = api_client.patch(
            f"/api/offers/{offer['id']}",
            json={"salaryMax": None, "notes": "final"},
            headers=auth_headers,
        )
        assert patched.status_code == 200
        assert patched.json()["salaryMax"] is None
        assert patched.json()["notes"] == "final"

        deleted = api_client.delete(f"/api/offers/{offer['id']}", headers=auth_headers)
        assert deleted.status_code == 204
        assert api_client.get(f"/api/offers/{offer['id']}", headers=auth_headers).status_code == 404

    def test_validation(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app = _create_application(api_client, auth_headers)
        bad_currency = api_client.post(
            f"/api/applications/{app['id']}/offers",
            json={"currency": "US"},
            headers=auth_headers,
        )
        assert bad_currency.status_code == 422

        bad_salary = api_client.post(
            f"/api/applications/{app['id']}/offers",
            json={"currency": "BRL", "salaryMin": 200, "salaryMax": 100},
            headers=auth_headers,
        )
        assert bad_salary.status_code == 422

    def test_unknown_application_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post(
            "/api/applications/9999/offers",
            json={"currency": "BRL"},
            headers=auth_headers,
        )
        assert response.status_code == 404
        assert (
            api_client.get("/api/applications/9999/offers", headers=auth_headers).status_code == 404
        )

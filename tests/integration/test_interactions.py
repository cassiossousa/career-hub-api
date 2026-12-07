"""Integration tests: recruiter interactions against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.payloads import PORTFOLIO_PAYLOAD, create_job

pytestmark = pytest.mark.integration


def _seed_application(client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
    job = create_job(client, auth_headers)
    app: dict[str, object] = client.post(
        "/api/applications", json={"jobId": job["id"]}, headers=auth_headers
    ).json()
    return app


INTERACTION_PAYLOAD = {
    "occurredOn": "2026-01-10",
    "occurredAt": "2026-01-10T14:30:00Z",
    "kind": "interview",
    "channel": "video",
    "outcome": "next_steps",
    "company": "Acme",
    "role": "Backend Engineer",
    "salaryMin": 90000,
    "salaryMax": 120000,
    "salaryCurrency": "USD",
    "resumeKind": "tailored",
    "resumeRef": "acme-backend.pdf",
    "notes": "Strong technical round",
    "transcript": "Recruiter: tell me about yourself...",
    "tags": ["backend"],
}


class TestInteractions:
    def test_crud_and_filters(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _seed_application(integration_client, auth_headers)
        contact: dict[str, object] = integration_client.post(
            "/api/contacts", json={"name": "Jane Doe"}, headers=auth_headers
        ).json()

        payload = {
            **INTERACTION_PAYLOAD,
            "applicationId": app["id"],
            "contactId": contact["id"],
        }
        created = integration_client.post("/api/interactions", json=payload, headers=auth_headers)
        assert created.status_code == 201, created.text
        interaction = created.json()
        assert interaction["kind"] == "interview"
        assert interaction["occurredOn"] == "2026-01-10"
        assert interaction["occurredAt"] == "2026-01-10T14:30:00Z"
        assert interaction["tags"] == ["backend"]
        interaction_id = interaction["id"]

        fetched = integration_client.get(
            f"/api/interactions/{interaction_id}", headers=auth_headers
        )
        assert fetched.status_code == 200
        assert fetched.json()["transcript"].startswith("Recruiter:")

        listed = integration_client.get(
            "/api/interactions",
            params={
                "kind": "interview",
                "applicationId": app["id"],
                "contactId": contact["id"],
                "from": "2026-01-01",
                "to": "2026-01-31",
                "q": "acme",
            },
            headers=auth_headers,
        )
        assert listed.status_code == 200
        body = listed.json()
        assert body["total"] == 1
        assert body["interactions"][0]["id"] == interaction_id

        patched = integration_client.patch(
            f"/api/interactions/{interaction_id}",
            json={"outcome": "positive", "company": None, "salaryCurrency": None},
            headers=auth_headers,
        )
        # clearing currency while bounds remain must fail merged-state validation
        assert patched.status_code == 422

        patched = integration_client.patch(
            f"/api/interactions/{interaction_id}",
            json={
                "outcome": "positive",
                "company": None,
                "salaryMin": None,
                "salaryMax": None,
                "salaryCurrency": None,
            },
            headers=auth_headers,
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["outcome"] == "positive"
        assert patched.json()["company"] is None
        assert patched.json()["salaryMin"] is None

        deleted = integration_client.delete(
            f"/api/interactions/{interaction_id}", headers=auth_headers
        )
        assert deleted.status_code == 204
        assert (
            integration_client.get(
                f"/api/interactions/{interaction_id}", headers=auth_headers
            ).status_code
            == 404
        )

    def test_standalone_and_ref_validation(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        # no links at all — a pre-application recruiter chat
        created = integration_client.post(
            "/api/interactions",
            json={"occurredOn": "2026-02-01", "kind": "conversation", "channel": "linkedin"},
            headers=auth_headers,
        )
        assert created.status_code == 201, created.text
        assert created.json()["applicationId"] is None

        missing_contact = integration_client.post(
            "/api/interactions",
            json={"occurredOn": "2026-02-01", "contactId": 999999},
            headers=auth_headers,
        )
        assert missing_contact.status_code == 404

        missing_app = integration_client.post(
            "/api/interactions",
            json={"occurredOn": "2026-02-01", "applicationId": 999999},
            headers=auth_headers,
        )
        assert missing_app.status_code == 404

    def test_link_survives_contact_delete(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        contact: dict[str, object] = integration_client.post(
            "/api/contacts", json={"name": "Temp Recruiter"}, headers=auth_headers
        ).json()
        created = integration_client.post(
            "/api/interactions",
            json={"occurredOn": "2026-03-01", "contactId": contact["id"]},
            headers=auth_headers,
        )
        assert created.status_code == 201
        interaction_id = created.json()["id"]

        deleted = integration_client.delete(f"/api/contacts/{contact['id']}", headers=auth_headers)
        assert deleted.status_code == 204

        fetched = integration_client.get(
            f"/api/interactions/{interaction_id}", headers=auth_headers
        )
        assert fetched.status_code == 200
        assert fetched.json()["contactId"] is None

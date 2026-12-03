"""Integration tests: contacts + application links against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from tests.integration.conftest import QueryCounter
from tests.integration.payloads import PORTFOLIO_PAYLOAD, create_job

pytestmark = pytest.mark.integration


def _seed_application(client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
    job = create_job(client, auth_headers)
    app: dict[str, object] = client.post(
        "/api/applications", json={"jobId": job["id"]}, headers=auth_headers
    ).json()
    return app


def _create_contact(
    client: TestClient, auth_headers: dict[str, str], name: str
) -> dict[str, object]:
    contact: dict[str, object] = client.post(
        "/api/contacts", json={"name": name}, headers=auth_headers
    ).json()
    return contact


def _assert_links(client: TestClient, auth_headers: dict[str, str], app_id: object) -> None:
    pairs = client.get(f"/api/applications/{app_id}/contacts", headers=auth_headers).json()
    assert len(pairs) == 2
    primaries = [p for p in pairs if p["isPrimary"]]
    assert len(primaries) == 1
    assert primaries[0]["contact"]["name"] == "Second"


def _post_link(
    client: TestClient,
    auth_headers: dict[str, str],
    path: str,
    *,
    primary: bool = False,
) -> Response:
    params = {"primary": "true"} if primary else None
    response: Response = client.post(path, params=params, headers=auth_headers)
    return response


class TestContacts:
    def test_crud(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        created = integration_client.post(
            "/api/contacts",
            json={
                "name": "Jane Recruiter",
                "role": "Recruiter",
                "email": "jane@acme.com",
                "phone": "+55 71 99999-0000",
                "linkedinUrl": "https://linkedin.com/in/jane",
                "company": "Acme",
                "notes": "Met at career fair",
            },
            headers=auth_headers,
        )
        assert created.status_code == 201, created.text
        contact = created.json()
        contact_id = contact["id"]
        assert contact["name"] == "Jane Recruiter"

        query_counter.count = 0
        listed = integration_client.get("/api/contacts", headers=auth_headers)
        assert listed.status_code == 200
        assert listed.json()["total"] == 1
        assert query_counter.count <= 2

        patched = integration_client.patch(
            f"/api/contacts/{contact_id}",
            json={"role": None, "notes": "Updated notes"},
            headers=auth_headers,
        )
        assert patched.status_code == 200
        assert patched.json()["role"] is None
        assert patched.json()["notes"] == "Updated notes"

        fetched = integration_client.get(f"/api/contacts/{contact_id}", headers=auth_headers)
        assert fetched.json()["company"] == "Acme"

        deleted = integration_client.delete(f"/api/contacts/{contact_id}", headers=auth_headers)
        assert deleted.status_code == 204
        assert (
            integration_client.get(f"/api/contacts/{contact_id}", headers=auth_headers).status_code
            == 404
        )

    def test_links_and_primary_demotion(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
    ) -> None:
        app = _seed_application(integration_client, auth_headers)
        first = _create_contact(integration_client, auth_headers, "First")
        second = _create_contact(integration_client, auth_headers, "Second")

        r1 = _post_link(
            integration_client,
            auth_headers,
            f"/api/applications/{app['id']}/contacts/{first['id']}",
            primary=True,
        )
        assert r1.status_code == 201, r1.text
        r2 = _post_link(
            integration_client,
            auth_headers,
            f"/api/applications/{app['id']}/contacts/{second['id']}",
            primary=True,
        )
        assert r2.status_code == 201, r2.text

        _assert_links(integration_client, auth_headers, app["id"])

        duplicate = _post_link(
            integration_client,
            auth_headers,
            f"/api/applications/{app['id']}/contacts/{first['id']}",
        )
        assert duplicate.status_code == 409

        detached = integration_client.delete(
            f"/api/applications/{app['id']}/contacts/{first['id']}", headers=auth_headers
        )
        assert detached.status_code == 204
        assert (
            integration_client.get(
                f"/api/applications/{app['id']}/contacts", headers=auth_headers
            ).json()[0]["contact"]["name"]
            == "Second"
        )

        missing_app = integration_client.post(
            f"/api/applications/999999/contacts/{first['id']}", headers=auth_headers
        )
        assert missing_app.status_code == 404

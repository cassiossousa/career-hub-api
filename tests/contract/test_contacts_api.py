"""Contract tests for contacts and application links."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD


def _create_application(api_client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    job = api_client.post("/api/jobs", json=JOB_PAYLOAD, headers=auth_headers).json()
    response = api_client.post("/api/applications", json={"jobId": job["id"]}, headers=auth_headers)
    app: dict[str, object] = response.json()
    return app


def _create_contact(api_client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    response = api_client.post(
        "/api/contacts",
        json={
            "name": "Jane Recruiter",
            "role": "Recruiter",
            "email": "jane@acme.com",
            "linkedinUrl": "https://linkedin.com/in/jane",
        },
        headers=auth_headers,
    )
    contact: dict[str, object] = response.json()
    return contact


class TestContacts:
    def test_crud(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        created = api_client.post(
            "/api/contacts",
            json={"name": "  Jane Doe  ", "email": "jane@acme.com", "company": "Acme"},
            headers=auth_headers,
        )
        assert created.status_code == 201, created.text
        contact = created.json()
        assert contact["name"] == "Jane Doe"
        assert contact["email"] == "jane@acme.com"

        listed = api_client.get("/api/contacts", headers=auth_headers)
        assert listed.json()["total"] == 1

        patched = api_client.patch(
            f"/api/contacts/{contact['id']}",
            json={"role": "Hiring Manager", "email": None},
            headers=auth_headers,
        )
        assert patched.status_code == 200
        assert patched.json()["role"] == "Hiring Manager"
        assert patched.json()["email"] is None

        deleted = api_client.delete(f"/api/contacts/{contact['id']}", headers=auth_headers)
        assert deleted.status_code == 204
        assert api_client.get("/api/contacts", headers=auth_headers).json()["total"] == 0

    def test_validation_errors(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        bad_email = api_client.post(
            "/api/contacts", json={"name": "Jane", "email": "nope"}, headers=auth_headers
        )
        assert bad_email.status_code == 422

        bad_url = api_client.post(
            "/api/contacts",
            json={"name": "Jane", "linkedinUrl": "notaurl"},
            headers=auth_headers,
        )
        assert bad_url.status_code == 422

    def test_not_found(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        assert api_client.get("/api/contacts/9999", headers=auth_headers).status_code == 404
        assert api_client.delete("/api/contacts/9999", headers=auth_headers).status_code == 404

    def test_requires_auth(self, api_client: TestClient) -> None:
        assert api_client.get("/api/contacts").status_code == 401


class TestApplicationContacts:
    def test_attach_list_detach(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app = _create_application(api_client, auth_headers)
        contact = _create_contact(api_client, auth_headers)
        app_id = app["id"]
        contact_id = contact["id"]

        attached = api_client.post(
            f"/api/applications/{app_id}/contacts/{contact_id}",
            params={"primary": "true"},
            headers=auth_headers,
        )
        assert attached.status_code == 201, attached.text
        assert attached.json()["isPrimary"] is True
        assert attached.json()["contact"]["name"] == "Jane Recruiter"

        listed = api_client.get(f"/api/applications/{app_id}/contacts", headers=auth_headers)
        assert len(listed.json()) == 1

        duplicate = api_client.post(
            f"/api/applications/{app_id}/contacts/{contact_id}", headers=auth_headers
        )
        assert duplicate.status_code == 409

        detached = api_client.delete(
            f"/api/applications/{app_id}/contacts/{contact_id}", headers=auth_headers
        )
        assert detached.status_code == 204
        assert (
            api_client.get(f"/api/applications/{app_id}/contacts", headers=auth_headers).json()
            == []
        )

    def test_attach_unknown_ids_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _create_application(api_client, auth_headers)
        contact = _create_contact(api_client, auth_headers)

        assert (
            api_client.post(
                f"/api/applications/9999/contacts/{contact['id']}", headers=auth_headers
            ).status_code
            == 404
        )
        assert (
            api_client.post(
                f"/api/applications/{app['id']}/contacts/9999", headers=auth_headers
            ).status_code
            == 404
        )
        assert (
            api_client.delete(
                f"/api/applications/9999/contacts/{contact['id']}", headers=auth_headers
            ).status_code
            == 404
        )

    def test_primary_demotes_previous(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _create_application(api_client, auth_headers)
        first = _create_contact(api_client, auth_headers)
        second = api_client.post(
            "/api/contacts", json={"name": "Second Person"}, headers=auth_headers
        ).json()

        api_client.post(
            f"/api/applications/{app['id']}/contacts/{first['id']}",
            params={"primary": "true"},
            headers=auth_headers,
        )
        api_client.post(
            f"/api/applications/{app['id']}/contacts/{second['id']}",
            params={"primary": "true"},
            headers=auth_headers,
        )

        pairs = api_client.get(
            f"/api/applications/{app['id']}/contacts", headers=auth_headers
        ).json()
        primaries = [p for p in pairs if p["isPrimary"]]
        assert len(primaries) == 1
        assert primaries[0]["contact"]["name"] == "Second Person"

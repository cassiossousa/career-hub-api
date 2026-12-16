"""Contract tests for cover letters."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD


def _create_application(api_client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    job = api_client.post("/api/jobs", json=JOB_PAYLOAD, headers=auth_headers).json()
    response = api_client.post("/api/applications", json={"jobId": job["id"]}, headers=auth_headers)
    app: dict[str, object] = response.json()
    return app


class TestCoverLetters:
    def test_get_put_delete(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app = _create_application(api_client, auth_headers)
        app_id = app["id"]

        missing = api_client.get(f"/api/applications/{app_id}/cover-letter", headers=auth_headers)
        assert missing.status_code == 404

        created = api_client.put(
            f"/api/applications/{app_id}/cover-letter",
            json={
                "locale": "en",
                "subject": "Backend Developer — Application",
                "bodyText": "Dear team,\n\nI am excited to apply.",
            },
            headers=auth_headers,
        )
        assert created.status_code == 200, created.text
        letter = created.json()
        assert letter["locale"] == "en"
        assert letter["applicationId"] == app_id

        fetched = api_client.get(f"/api/applications/{app_id}/cover-letter", headers=auth_headers)
        assert fetched.json()["bodyText"] == "Dear team,\n\nI am excited to apply."

        updated = api_client.put(
            f"/api/applications/{app_id}/cover-letter",
            json={"locale": "pt-BR", "bodyText": "Olá, equipe."},
            headers=auth_headers,
        )
        assert updated.status_code == 200
        assert updated.json()["id"] == letter["id"]
        assert updated.json()["locale"] == "pt-BR"
        assert updated.json()["subject"] is None

        deleted = api_client.delete(
            f"/api/applications/{app_id}/cover-letter", headers=auth_headers
        )
        assert deleted.status_code == 204
        assert (
            api_client.get(
                f"/api/applications/{app_id}/cover-letter", headers=auth_headers
            ).status_code
            == 404
        )

    def test_validation(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app = _create_application(api_client, auth_headers)
        bad_locale = api_client.put(
            f"/api/applications/{app['id']}/cover-letter",
            json={"locale": "not a locale!!", "bodyText": "x"},
            headers=auth_headers,
        )
        assert bad_locale.status_code == 422

        empty_body = api_client.put(
            f"/api/applications/{app['id']}/cover-letter",
            json={"locale": "en", "bodyText": "   "},
            headers=auth_headers,
        )
        assert empty_body.status_code == 422

    def test_unknown_application_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        assert (
            api_client.get("/api/applications/9999/cover-letter", headers=auth_headers).status_code
            == 404
        )
        assert (
            api_client.put(
                "/api/applications/9999/cover-letter",
                json={"locale": "en", "bodyText": "x"},
                headers=auth_headers,
            ).status_code
            == 404
        )

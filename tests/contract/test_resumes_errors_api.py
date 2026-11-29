"""Contract tests for resume endpoints — 404 and 422 error paths."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.resume_fixtures import RESUME_PAYLOAD, _create_application


class TestResumeErrors:
    def test_missing_application_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        assert (
            api_client.put(
                "/api/applications/9999/resume", json=RESUME_PAYLOAD, headers=auth_headers
            ).status_code
            == 404
        )
        assert (
            api_client.get("/api/applications/9999/resume", headers=auth_headers).status_code == 404
        )
        assert (
            api_client.post(
                "/api/resumes",
                json={**RESUME_PAYLOAD, "applicationId": 9999},
                headers=auth_headers,
            ).status_code
            == 404
        )

    def test_missing_resume_404(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app = _create_application(api_client, auth_headers)
        assert (
            api_client.get(
                f"/api/applications/{app['id']}/resume", headers=auth_headers
            ).status_code
            == 404
        )
        assert api_client.get("/api/resumes/9999", headers=auth_headers).status_code == 404
        assert (
            api_client.put(
                "/api/resumes/9999", json=RESUME_PAYLOAD, headers=auth_headers
            ).status_code
            == 404
        )

    def test_validation_422(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app = _create_application(api_client, auth_headers)
        # missing required summary
        no_summary = {k: v for k, v in RESUME_PAYLOAD.items() if k != "summary"}
        assert (
            api_client.put(
                f"/api/applications/{app['id']}/resume", json=no_summary, headers=auth_headers
            ).status_code
            == 422
        )
        # bad education month
        bad_month = {
            **RESUME_PAYLOAD,
            "education": [{"institution": "X", "degree": "D", "start": "2019-13"}],
        }
        assert (
            api_client.put(
                f"/api/applications/{app['id']}/resume", json=bad_month, headers=auth_headers
            ).status_code
            == 422
        )
        # extra field rejected
        assert (
            api_client.put(
                f"/api/applications/{app['id']}/resume",
                json={**RESUME_PAYLOAD, "bogus": 1},
                headers=auth_headers,
            ).status_code
            == 422
        )
        # certification year out of bounds
        bad_year = {
            **RESUME_PAYLOAD,
            "certifications": [{"name": "X", "year": 1700}],
        }
        assert (
            api_client.put(
                f"/api/applications/{app['id']}/resume", json=bad_year, headers=auth_headers
            ).status_code
            == 422
        )

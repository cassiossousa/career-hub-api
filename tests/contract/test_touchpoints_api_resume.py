"""Contract tests for touchpoint resume/application link rules."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD
from tests.contract.touchpoint_fixtures import _create_application, _seed_resume


class TestTouchpointResumeLink:
    def test_resume_must_belong_to_application(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app_a = _create_application(api_client, auth_headers)
        # second application needs a distinct job (one application per job)
        job_b = api_client.post(
            "/api/jobs",
            json={**JOB_PAYLOAD, "url": "https://example.com/jobs/2", "title": "Other"},
            headers=auth_headers,
        ).json()
        app_b = api_client.post(
            "/api/applications", json={"jobId": job_b["id"]}, headers=auth_headers
        ).json()

        resume_id = _seed_resume(api_client, auth_headers, app_a["id"])

        ok = api_client.post(
            "/api/touchpoints",
            json={
                "occurredOn": "2026-01-10",
                "applicationId": app_a["id"],
                "resumeId": resume_id,
            },
            headers=auth_headers,
        )
        assert ok.status_code == 201, ok.text

        bad = api_client.post(
            "/api/touchpoints",
            json={
                "occurredOn": "2026-01-10",
                "applicationId": app_b["id"],
                "resumeId": resume_id,
            },
            headers=auth_headers,
        )
        assert bad.status_code == 422

        # resumeId without applicationId is rejected
        no_app = api_client.post(
            "/api/touchpoints",
            json={"occurredOn": "2026-01-10", "resumeId": resume_id},
            headers=auth_headers,
        )
        assert no_app.status_code == 422

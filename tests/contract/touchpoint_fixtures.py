"""Shared HTTP helpers for touchpoint contract tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD


def _create_application(api_client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    job = api_client.post("/api/jobs", json=JOB_PAYLOAD, headers=auth_headers).json()
    response = api_client.post("/api/applications", json={"jobId": job["id"]}, headers=auth_headers)
    app: dict[str, object] = response.json()
    return app


def _create_contact(api_client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    contact: dict[str, object] = api_client.post(
        "/api/contacts", json={"name": "Jane Doe"}, headers=auth_headers
    ).json()
    return contact


def _seed_resume(
    api_client: TestClient, auth_headers: dict[str, str], application_id: object
) -> object:
    """PUT a resume on a still-``saved`` application and return its id."""
    resume_payload = {
        "locale": "en",
        "summary": "Tailored",
        "basics": {"fullName": "Cassio"},
    }
    put = api_client.put(
        f"/api/applications/{application_id}/resume", json=resume_payload, headers=auth_headers
    )
    assert put.status_code == 200, put.text
    resumes = api_client.get("/api/resumes", headers=auth_headers).json()
    return resumes["resumes"][0]["id"]

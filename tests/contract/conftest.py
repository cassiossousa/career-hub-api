"""Shared contract fixtures: TestClient backed by in-memory fake repositories."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from job_tracker_api.api.application import create_app
from job_tracker_api.infrastructure.config import Settings
from tests.contract.api_wiring import wire_contract_services

JOB_PAYLOAD = {
    "source": "manual",
    "url": "https://example.com/jobs/1",
    "title": "Backend Dev",
    "company": "Acme",
    "location": "Salvador",
    "area": "backend",
    "level": "junior",
}


def create_application(client: TestClient, headers: dict[str, str]) -> dict[str, object]:
    """Create a job + saved application; returns the application payload."""
    job = client.post("/api/jobs", json=JOB_PAYLOAD, headers=headers).json()
    response = client.post("/api/applications", json={"jobId": job["id"]}, headers=headers)
    app: dict[str, object] = response.json()
    return app


def enqueue_apply(client: TestClient, headers: dict[str, str], app_id: object) -> dict[str, object]:
    """Enqueue an apply run for an application; returns the run payload."""
    response = client.post(f"/api/applications/{app_id}/apply", headers=headers)
    assert response.status_code == 201, response.text
    run: dict[str, object] = response.json()
    return run


PORTFOLIO_PAYLOAD = {
    "locale": "en",
    "basics": {
        "fullName": "Cassio",
        "headline": "Backend developer",
        "subtitle": "Builds APIs",
        "location": "Brazil",
    },
}

SKILLS_RESUME_PAYLOAD = {
    "locale": "en",
    "summary": "Tailored resume",
    "basics": PORTFOLIO_PAYLOAD["basics"],
    "experience": [
        {
            "company": "Acme",
            "role": "Engineer",
            "start": "2023-01",
            "bullets": [
                {"text": "Built the dashboard", "skills": ["React", "Figma"]},
                {"text": "Modeled data", "skills": ["Postgres"]},
            ],
        }
    ],
    "projects": [
        {
            "slug": "api",
            "title": "API Service",
            "summary": "REST API",
            "technologies": ["FastAPI"],
        }
    ],
}


def create_skill(
    client: TestClient, headers: dict[str, str], name: str, group: str
) -> dict[str, object]:
    response = client.post("/api/skills", json={"name": name, "group": group}, headers=headers)
    assert response.status_code == 201, response.text
    skill: dict[str, object] = response.json()
    return skill


def seed_resume(client: TestClient, headers: dict[str, str]) -> int:
    job = client.post("/api/jobs", json=JOB_PAYLOAD, headers=headers).json()
    app = client.post("/api/applications", json={"jobId": job["id"]}, headers=headers).json()
    response = client.put(
        f"/api/applications/{app['id']}/resume", json=SKILLS_RESUME_PAYLOAD, headers=headers
    )
    assert response.status_code == 200, response.text
    app_id: int = app["id"]
    return app_id


@pytest.fixture
def api_client(settings: Settings) -> Iterator[TestClient]:
    app: FastAPI = create_app(settings)
    wire_contract_services(app)
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()

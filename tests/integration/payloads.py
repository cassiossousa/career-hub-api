"""Shared payloads and helpers for job-tracker integration tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

JOB_PAYLOAD: dict[str, object] = {
    "source": "gupy",
    "externalId": "gupy-123",
    "url": "https://gupy.io/job/123",
    "title": "Backend Developer",
    "company": "Acme",
    "location": "Salvador",
    "area": "backend",
    "level": "mid",
    "remote": False,
    "postedAt": "2025-06-01T12:00:00Z",
    "matchScore": 82,
    "requirements": [
        {"text": "Python 3.12", "classification": "proven", "weight": 8},
        {"text": "Kubernetes", "classification": "unproven", "weight": 4},
    ],
}

PORTFOLIO_PAYLOAD: dict[str, object] = {
    "locale": "en",
    "basics": {
        "fullName": "Cassio",
        "headline": "Backend developer",
        "subtitle": "Builds APIs",
        "username": "cassi",
        "location": "Brazil",
    },
    "experience": [
        {
            "company": "Acme",
            "role": "Software Engineer",
            "start": "2023-01",
            "bullets": [{"text": "Built APIs", "skills": ["Python", "FastAPI"]}],
        }
    ],
    "skillGroups": [{"category": "backend", "items": ["Python", "TypeScript"]}],
    "filters": {"levels": ["mid", "senior"], "remoteOnly": True},
}

RESUME_PAYLOAD: dict[str, object] = {
    "locale": "en",
    "summary": "Backend developer focused on APIs",
    "basics": {
        "fullName": "Cassio",
        "headline": "Backend developer",
        "subtitle": "Builds APIs",
        "username": "cassi",
        "location": "Brazil",
    },
    "experience": [
        {
            "company": "Acme",
            "role": "Software Engineer",
            "start": "2023-01",
            "bullets": [{"text": "Built APIs", "skills": ["Python"]}],
        }
    ],
    "education": [{"institution": "UFBA", "degree": "BSc", "start": "2019-03"}],
    "certifications": [{"name": "AWS SA", "year": 2024}],
    "languages": [{"name": "Portuguese"}],
}


def create_job(
    client: TestClient, headers: dict[str, str], **overrides: object
) -> dict[str, object]:
    payload = {**JOB_PAYLOAD, **overrides}
    response = client.post("/api/jobs", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    result: dict[str, object] = response.json()
    return result

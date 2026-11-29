"""Shared resume payload and application factory for contract tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

RESUME_PAYLOAD: dict[str, object] = {
    "locale": "en",
    "summary": "Backend developer focused on APIs",
    "basics": {
        "fullName": "Cassio",
        "headline": "Backend developer",
        "subtitle": "Builds APIs",
        "location": "Brazil",
        "links": [{"kind": "email", "url": "mailto:c@x.com"}],
    },
    "experience": [
        {
            "company": "Acme",
            "role": "Software Engineer",
            "start": "2023-01",
            "bullets": [{"text": "Built APIs", "skills": ["Python"]}],
        }
    ],
    "education": [
        {
            "institution": "UFBA",
            "degree": "BSc Computer Science",
            "start": "2019-03",
            "end": "2023-12",
        }
    ],
    "certifications": [{"name": "AWS SA", "issuer": "Amazon", "year": 2024}],
    "languages": [{"name": "Portuguese", "proficiency": "native"}],
}


def _create_application(client: TestClient, headers: dict[str, str]) -> dict[str, object]:
    created = client.post("/api/applications", json={"jobId": 1}, headers=headers)
    assert created.status_code == 201, created.text
    result: dict[str, object] = created.json()
    return result

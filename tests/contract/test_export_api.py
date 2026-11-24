"""Contract tests for GET /api/export/applications."""

from __future__ import annotations

import csv
import io
import json

import pytest
from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD

AUTH = {"Authorization": "Bearer test-api-key-0123456789abcdef0123456789"}

PORTFOLIO_PAYLOAD = {
    "locale": "en",
    "basics": {
        "fullName": "Cassio",
        "headline": "Backend developer",
        "subtitle": "Builds APIs",
        "username": "cassi",
        "location": "Brazil",
    },
}


@pytest.fixture
def seeded_app(api_client: TestClient) -> dict[str, object]:
    api_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=AUTH)
    job = api_client.post("/api/jobs", json=JOB_PAYLOAD, headers=AUTH).json()
    app = api_client.post(
        "/api/applications",
        json={"jobId": job["id"], "status": "applied", "tags": ["priority"]},
        headers=AUTH,
    ).json()
    return {"job": job, "application": app}


def test_export_csv(api_client: TestClient, seeded_app: dict[str, object]) -> None:
    response = api_client.get("/api/export/applications", headers=AUTH)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    disposition = response.headers["content-disposition"]
    assert "attachment" in disposition
    assert "applications-" in disposition
    assert disposition.endswith('.csv"')
    assert "X-Export-Truncated" not in response.headers

    text = response.content.decode("utf-8")
    assert text.startswith("\ufeff")
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    assert rows[0][0] == "application_id"
    assert len(rows) == 2
    data = dict(zip(rows[0], rows[1], strict=True))
    app = seeded_app["application"]
    job = seeded_app["job"]
    assert isinstance(app, dict)
    assert isinstance(job, dict)
    assert data["application_id"] == str(app["id"])
    assert data["job_id"] == str(job["id"])
    assert data["title"] == "Backend Dev"
    assert data["status"] == "applied"
    assert data["tags"] == "priority"


def test_export_json(api_client: TestClient, seeded_app: dict[str, object]) -> None:
    response = api_client.get("/api/export/applications", params={"format": "json"}, headers=AUTH)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["content-disposition"].startswith("attachment")
    assert response.headers["content-disposition"].endswith('.json"')
    data = json.loads(response.content)
    assert isinstance(data, list)
    assert len(data) == 1
    row = data[0]
    assert isinstance(row, dict)
    app = seeded_app["application"]
    assert isinstance(app, dict)
    assert row["application_id"] == str(app["id"])
    assert row["status"] == "applied"


def test_export_filters(api_client: TestClient, seeded_app: dict[str, object]) -> None:
    filtered = api_client.get(
        "/api/export/applications",
        params={"status": "rejected"},
        headers=AUTH,
    )
    rows = list(csv.reader(io.StringIO(filtered.content.decode("utf-8").lstrip("\ufeff"))))
    assert len(rows) == 1  # header only

    by_tag = api_client.get("/api/export/applications", params={"tag": "priority"}, headers=AUTH)
    rows = list(csv.reader(io.StringIO(by_tag.content.decode("utf-8").lstrip("\ufeff"))))
    assert len(rows) == 2


def test_export_requires_auth(api_client: TestClient) -> None:
    assert api_client.get("/api/export/applications").status_code == 401


def test_export_rejects_bad_format(api_client: TestClient) -> None:
    response = api_client.get("/api/export/applications", params={"format": "xml"}, headers=AUTH)
    assert response.status_code == 422


def test_export_documents_csv_and_json_content_types(api_client: TestClient) -> None:
    spec = api_client.get("/openapi.json").json()
    content = spec["paths"]["/api/export/applications"]["get"]["responses"]["200"]["content"]
    assert "text/csv" in content
    assert "application/json" in content

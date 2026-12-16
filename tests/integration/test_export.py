"""Integration tests: application export against real PostgreSQL."""

from __future__ import annotations

import csv
import io
import json

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import QueryCounter
from tests.integration.payloads import JOB_PAYLOAD, PORTFOLIO_PAYLOAD, create_job

pytestmark = pytest.mark.integration


def _seed(integration_client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    integration_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
    job = create_job(integration_client, auth_headers)
    response = integration_client.post(
        "/api/applications",
        json={"jobId": job["id"], "status": "applied", "tags": ["priority"]},
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    return {"job": job, "application": response.json()}


class TestExport:
    def test_export_csv_and_json(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        seeded = _seed(integration_client, auth_headers)
        query_counter.count = 0
        csv_response = integration_client.get("/api/export/applications", headers=auth_headers)
        assert csv_response.status_code == 200
        assert csv_response.headers["content-type"].startswith("text/csv")
        assert "attachment" in csv_response.headers["content-disposition"]
        assert query_counter.count <= 3

        text = csv_response.content.decode("utf-8")
        assert text.startswith("\ufeff")
        rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
        assert len(rows) == 2
        header = rows[0]
        data = dict(zip(header, rows[1], strict=True))
        app = seeded["application"]
        job = seeded["job"]
        assert isinstance(app, dict)
        assert isinstance(job, dict)
        assert data["application_id"] == str(app["id"])
        assert data["job_id"] == str(job["id"])
        assert data["title"] == JOB_PAYLOAD["title"]
        assert data["tags"] == "priority"

        json_response = integration_client.get(
            "/api/export/applications", params={"format": "json"}, headers=auth_headers
        )
        assert json_response.status_code == 200
        payload = json.loads(json_response.content)
        assert isinstance(payload, list)
        assert len(payload) == 1
        assert payload[0]["status"] == "applied"

    def test_export_status_filter(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        _seed(integration_client, auth_headers)
        response = integration_client.get(
            "/api/export/applications",
            params={"status": "rejected"},
            headers=auth_headers,
        )
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8").lstrip("\ufeff"))))
        assert len(rows) == 1  # header only

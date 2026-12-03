"""Contract tests for the ingestion API surface."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.contract.api_wiring import STUB_INGESTED_JOB


def test_trigger_run_for_source_returns_run(
    api_client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = api_client.post(
        "/api/ingestion/runs", json={"source": "remote"}, headers=auth_headers
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["total"] == 1
    run = body["runs"][0]
    assert run["source"] == "remote"
    assert run["status"] == "succeeded"
    assert run["fetched"] == 1
    assert run["inserted"] == 1
    assert run["id"] >= 1


def test_trigger_run_unsupported_source_fails_honestly(
    api_client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = api_client.post("/api/ingestion/runs", json={"source": "gupy"}, headers=auth_headers)
    assert response.status_code == 201, response.text
    run = response.json()["runs"][0]
    assert run["status"] == "failed"
    assert run["error"]


def test_trigger_run_all_sources(api_client: TestClient, auth_headers: dict[str, str]) -> None:
    response = api_client.post("/api/ingestion/runs", json={}, headers=auth_headers)
    assert response.status_code == 201, response.text
    body = response.json()
    sources = {run["source"] for run in body["runs"]}
    assert "remote" in sources
    assert "manual" not in sources
    assert "other" not in sources


def test_ingested_job_visible_in_jobs_list(
    api_client: TestClient, auth_headers: dict[str, str]
) -> None:
    api_client.post("/api/ingestion/runs", json={"source": "remote"}, headers=auth_headers)
    response = api_client.get("/api/jobs", headers=auth_headers)
    assert response.status_code == 200
    urls = {job["url"] for job in response.json()["jobs"]}
    assert STUB_INGESTED_JOB.url in urls


def test_list_and_get_run(api_client: TestClient, auth_headers: dict[str, str]) -> None:
    created = api_client.post(
        "/api/ingestion/runs", json={"source": "remote"}, headers=auth_headers
    ).json()["runs"][0]
    listing = api_client.get("/api/ingestion/runs", headers=auth_headers)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    detail = api_client.get(f"/api/ingestion/runs/{created['id']}", headers=auth_headers)
    assert detail.status_code == 200
    assert detail.json()["source"] == "remote"


def test_get_run_not_found(api_client: TestClient, auth_headers: dict[str, str]) -> None:
    response = api_client.get("/api/ingestion/runs/9999", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_ingestion_requires_auth(api_client: TestClient) -> None:
    assert api_client.get("/api/ingestion/runs").status_code == 401
    assert api_client.post("/api/ingestion/runs", json={}).status_code == 401


def test_ingestion_rejects_unknown_source(
    api_client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = api_client.post(
        "/api/ingestion/runs", json={"source": "myspace"}, headers=auth_headers
    )
    assert response.status_code == 422


def test_reevaluate_filters_endpoint(api_client: TestClient, auth_headers: dict[str, str]) -> None:
    api_client.post("/api/ingestion/runs", json={"source": "remote"}, headers=auth_headers)
    response = api_client.post("/api/ingestion/reevaluate", json={}, headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["evaluated"] >= 1
    assert body["truncated"] is False


def test_reevaluate_filters_with_source(
    api_client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = api_client.post(
        "/api/ingestion/reevaluate", json={"source": "remote"}, headers=auth_headers
    )
    assert response.status_code == 200


@pytest.mark.parametrize(
    ("method", "path"), [("get", "/api/ingestion/runs"), ("post", "/api/ingestion/runs")]
)
def test_ingestion_routes_reject_bad_pagination(
    api_client: TestClient, auth_headers: dict[str, str], method: str, path: str
) -> None:
    if method == "get":
        response = api_client.get(f"{path}?limit=0", headers=auth_headers)
    else:
        response = api_client.post(path, json={"source": "bogus"}, headers=auth_headers)
    assert response.status_code == 422

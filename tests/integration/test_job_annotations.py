"""Integration tests: job annotations against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.payloads import create_job

pytestmark = pytest.mark.integration


def _job_ids(client: TestClient, headers: dict[str, str], **params: str) -> list[object]:
    response = client.get("/api/jobs", params=params, headers=headers)
    assert response.status_code == 200
    return [job["id"] for job in response.json()["jobs"]]


class TestJobAnnotations:
    def test_favorite_discard_restore_roundtrip(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = create_job(integration_client, auth_headers)
        job_id = job["id"]

        favorited = integration_client.put(f"/api/jobs/{job_id}/favorite", headers=auth_headers)
        assert favorited.status_code == 200
        assert favorited.json()["isFavorite"] is True
        assert job_id in _job_ids(integration_client, auth_headers, favorite="true")

        discarded = integration_client.post(f"/api/jobs/{job_id}/discard", headers=auth_headers)
        assert discarded.status_code == 200
        assert discarded.json()["discardedAt"] is not None
        assert job_id not in _job_ids(integration_client, auth_headers)
        assert job_id in _job_ids(integration_client, auth_headers, discarded="only")

        restored = integration_client.post(f"/api/jobs/{job_id}/restore", headers=auth_headers)
        assert restored.status_code == 200
        assert restored.json()["discardedAt"] is None
        assert job_id in _job_ids(integration_client, auth_headers)

    def test_notes_crud_against_real_db(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = create_job(integration_client, auth_headers)
        job_id = job["id"]

        created = integration_client.post(
            f"/api/jobs/{job_id}/notes",
            json={"body": "First note"},
            headers=auth_headers,
        )
        assert created.status_code == 201
        note = created.json()
        second = integration_client.post(
            f"/api/jobs/{job_id}/notes",
            json={"body": "Second note"},
            headers=auth_headers,
        )
        assert second.status_code == 201

        listed = integration_client.get(f"/api/jobs/{job_id}/notes", headers=auth_headers)
        assert listed.status_code == 200
        notes = listed.json()["notes"]
        assert [n["body"] for n in notes] == ["First note", "Second note"]
        assert all(n["jobId"] == job_id for n in notes)

        assert (
            integration_client.delete(f"/api/notes/{note['id']}", headers=auth_headers).status_code
            == 204
        )
        remaining = integration_client.get(f"/api/jobs/{job_id}/notes", headers=auth_headers)
        assert [n["id"] for n in remaining.json()["notes"]] == [second.json()["id"]]

    def test_annotation_endpoints_404_on_missing_ids(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        assert (
            integration_client.put("/api/jobs/999999/favorite", headers=auth_headers).status_code
            == 404
        )
        assert (
            integration_client.post("/api/jobs/999999/discard", headers=auth_headers).status_code
            == 404
        )
        assert (
            integration_client.get("/api/jobs/999999/notes", headers=auth_headers).status_code
            == 404
        )
        assert (
            integration_client.delete("/api/notes/999999", headers=auth_headers).status_code == 404
        )

    def test_discarded_include_filter_returns_all(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = create_job(integration_client, auth_headers)
        integration_client.post(f"/api/jobs/{job['id']}/discard", headers=auth_headers)

        excluded = _job_ids(integration_client, auth_headers)
        included = _job_ids(integration_client, auth_headers, discarded="include")
        only = _job_ids(integration_client, auth_headers, discarded="only")

        assert job["id"] not in excluded
        assert job["id"] in included
        assert job["id"] in only

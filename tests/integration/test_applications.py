"""Integration tests: applications pipeline against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import QueryCounter
from tests.integration.payloads import PORTFOLIO_PAYLOAD, create_job

pytestmark = pytest.mark.integration


def _assert_event_kinds(
    client: TestClient,
    auth_headers: dict[str, str],
    app_id: object,
    counter: QueryCounter,
) -> None:
    counter.count = 0
    events = client.get(f"/api/applications/{app_id}/events", headers=auth_headers)
    assert events.status_code == 200
    payload = events.json()
    assert payload["total"] == 4
    assert [e["kind"] for e in payload["events"]] == [
        "follow_up_set",
        "note_added",
        "status_changed",
        "created",
    ]
    assert counter.count <= 3


def _assert_tag_and_follow_up_filters(client: TestClient, auth_headers: dict[str, str]) -> None:
    by_tag = client.get("/api/applications", params={"tag": "fintech"}, headers=auth_headers)
    assert by_tag.json()["total"] == 1
    due = client.get("/api/applications", params={"followUp": "due"}, headers=auth_headers)
    assert due.json()["total"] == 0
    upcoming = client.get(
        "/api/applications", params={"followUp": "upcoming"}, headers=auth_headers
    )
    assert upcoming.json()["total"] == 1


class TestApplications:
    def test_pipeline_and_constraints(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        # applications require the singleton portfolio to exist
        missing = integration_client.post(
            "/api/applications", json={"jobId": 1}, headers=auth_headers
        )
        assert missing.status_code == 404

        integration_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        job = create_job(integration_client, auth_headers)

        query_counter.count = 0
        created = integration_client.post(
            "/api/applications", json={"jobId": job["id"]}, headers=auth_headers
        )
        assert created.status_code == 201, created.text
        app = created.json()
        assert app["status"] == "saved"
        assert query_counter.count <= 5

        duplicate = integration_client.post(
            "/api/applications", json={"jobId": job["id"]}, headers=auth_headers
        )
        assert duplicate.status_code == 409

        moved = integration_client.patch(
            f"/api/applications/{app['id']}",
            json={"status": "applied", "appliedAt": "2025-06-02"},
            headers=auth_headers,
        )
        assert moved.status_code == 200
        assert moved.json()["status"] == "applied"
        assert moved.json()["appliedAt"] == "2025-06-02"

        listed = integration_client.get(
            "/api/applications",
            params={"status": "applied", "jobId": job["id"]},
            headers=auth_headers,
        )
        assert listed.json()["total"] == 1

        missing_app = integration_client.get("/api/applications/999999", headers=auth_headers)
        assert missing_app.status_code == 404

    def test_events_tags_and_follow_up(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        integration_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        job = create_job(integration_client, auth_headers)
        created = integration_client.post(
            "/api/applications",
            json={"jobId": job["id"], "tags": ["backend", "fintech"]},
            headers=auth_headers,
        )
        assert created.status_code == 201
        app = created.json()
        assert app["tags"] == ["backend", "fintech"]
        assert app["followUpAt"] is None

        patched = integration_client.patch(
            f"/api/applications/{app['id']}",
            json={
                "status": "interview",
                "followUpAt": "2030-01-01T10:00:00Z",
                "notes": "panel scheduled",
            },
            headers=auth_headers,
        )
        assert patched.status_code == 200
        assert patched.json()["followUpAt"] == "2030-01-01T10:00:00Z"

        _assert_event_kinds(integration_client, auth_headers, app["id"], query_counter)
        _assert_tag_and_follow_up_filters(integration_client, auth_headers)

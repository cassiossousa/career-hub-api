"""Integration tests: interviews + calendar feed against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import QueryCounter
from tests.integration.payloads import PORTFOLIO_PAYLOAD, create_job

pytestmark = pytest.mark.integration

INTERVIEW_PAYLOAD = {
    "scheduledAt": "2030-05-20T14:00:00Z",
    "durationMinutes": 90,
    "mode": "onsite",
    "roundLabel": "Final round",
    "location": "Office",
}


def _seed_application(client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
    job = create_job(client, auth_headers)
    app: dict[str, object] = client.post(
        "/api/applications",
        json={"jobId": job["id"], "followUpAt": "2030-06-01T09:00:00Z"},
        headers=auth_headers,
    ).json()
    return app


def _assert_calendar_feed(
    client: TestClient, auth_headers: dict[str, str], counter: QueryCounter
) -> None:
    counter.count = 0
    ics = client.get(
        "/api/calendar.ics",
        params={"from": "2030-01-01T00:00:00Z", "to": "2031-01-01T00:00:00Z"},
        headers=auth_headers,
    )
    assert ics.status_code == 200
    assert ics.headers["content-type"].startswith("text/calendar")
    body = ics.text
    assert "UID:interview-" in body
    assert "UID:followup-" in body
    assert "DTSTART:20300520T140000Z" in body
    assert "DTSTART;VALUE=DATE:20300601" in body
    # bounded: interviews + follow-ups + batched app/job lookups
    assert counter.count <= 8


class TestInterviews:
    def test_crud_and_calendar_feed(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        app = _seed_application(integration_client, auth_headers)

        created = integration_client.post(
            f"/api/applications/{app['id']}/interviews",
            json=INTERVIEW_PAYLOAD,
            headers=auth_headers,
        )
        assert created.status_code == 201, created.text
        interview = created.json()
        assert interview["outcome"] == "pending"

        _assert_calendar_feed(integration_client, auth_headers, query_counter)

        patched = integration_client.patch(
            f"/api/interviews/{interview['id']}",
            json={"outcome": "completed", "notes": "went well"},
            headers=auth_headers,
        )
        assert patched.status_code == 200
        assert patched.json()["outcome"] == "completed"
        assert patched.json()["notes"] == "went well"

        listed = integration_client.get(
            f"/api/applications/{app['id']}/interviews", headers=auth_headers
        )
        assert listed.json()["total"] == 1

        deleted = integration_client.delete(
            f"/api/interviews/{interview['id']}", headers=auth_headers
        )
        assert deleted.status_code == 204
        assert (
            integration_client.get(
                f"/api/interviews/{interview['id']}", headers=auth_headers
            ).status_code
            == 404
        )

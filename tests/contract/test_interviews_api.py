"""Contract tests for interview scheduling and the iCalendar feed."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD


def _create_application(api_client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    job = api_client.post("/api/jobs", json=JOB_PAYLOAD, headers=auth_headers).json()
    response = api_client.post("/api/applications", json={"jobId": job["id"]}, headers=auth_headers)
    app: dict[str, object] = response.json()
    return app


INTERVIEW_PAYLOAD = {
    "scheduledAt": "2026-02-01T14:00:00Z",
    "durationMinutes": 60,
    "mode": "video",
    "roundLabel": "Technical",
    "location": "Google Meet",
}


def _create_interview(
    api_client: TestClient, auth_headers: dict[str, str], app_id: object
) -> dict[str, object]:
    created = api_client.post(
        f"/api/applications/{app_id}/interviews",
        json=INTERVIEW_PAYLOAD,
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    interview: dict[str, object] = created.json()
    return interview


def _assert_calendar_feed(api_client: TestClient, auth_headers: dict[str, str]) -> None:
    ics = api_client.get(
        "/api/calendar.ics",
        params={"from": "2026-01-01T00:00:00Z", "to": "2026-03-01T00:00:00Z"},
        headers=auth_headers,
    )
    assert ics.status_code == 200
    assert ics.headers["content-type"].startswith("text/calendar")
    body = ics.text
    assert "BEGIN:VCALENDAR" in body
    assert "UID:interview-" in body
    assert "DTSTART:20260201T140000Z" in body


class TestInterviews:
    def test_crud_and_calendar(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app = _create_application(api_client, auth_headers)
        app_id = app["id"]

        interview = _create_interview(api_client, auth_headers, app_id)
        assert interview["outcome"] == "pending"
        assert interview["mode"] == "video"

        listed = api_client.get(f"/api/applications/{app_id}/interviews", headers=auth_headers)
        assert listed.json()["total"] == 1

        patched = api_client.patch(
            f"/api/interviews/{interview['id']}",
            json={"outcome": "completed", "location": None},
            headers=auth_headers,
        )
        assert patched.status_code == 200
        assert patched.json()["outcome"] == "completed"
        assert patched.json()["location"] is None

        fetched = api_client.get(f"/api/interviews/{interview['id']}", headers=auth_headers)
        assert fetched.json()["roundLabel"] == "Technical"

        _assert_calendar_feed(api_client, auth_headers)

        deleted = api_client.delete(f"/api/interviews/{interview['id']}", headers=auth_headers)
        assert deleted.status_code == 204
        assert (
            api_client.get(f"/api/interviews/{interview['id']}", headers=auth_headers).status_code
            == 404
        )

    def test_interviews_require_existing_application(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post(
            "/api/applications/9999/interviews",
            json={"scheduledAt": "2026-02-01T14:00:00Z"},
            headers=auth_headers,
        )
        assert response.status_code == 404
        listed = api_client.get("/api/applications/9999/interviews", headers=auth_headers)
        assert listed.status_code == 404

    def test_interview_validation(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _create_application(api_client, auth_headers)
        naive = api_client.post(
            f"/api/applications/{app['id']}/interviews",
            json={"scheduledAt": "2026-02-01T14:00:00"},
            headers=auth_headers,
        )
        assert naive.status_code == 422
        bad_mode = api_client.post(
            f"/api/applications/{app['id']}/interviews",
            json={"scheduledAt": "2026-02-01T14:00:00Z", "mode": "hologram"},
            headers=auth_headers,
        )
        assert bad_mode.status_code == 422

    def test_calendar_rejects_bad_range(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.get(
            "/api/calendar.ics",
            params={"from": "2026-03-01T00:00:00Z", "to": "2026-01-01T00:00:00Z"},
            headers=auth_headers,
        )
        assert response.status_code == 422

    def test_calendar_rejects_non_iso_datetimes(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        for params in ({"to": "0.5"}, {"from": "1700000000"}, {"to": "not a date"}):
            response = api_client.get("/api/calendar.ics", params=params, headers=auth_headers)
            assert response.status_code == 422, params

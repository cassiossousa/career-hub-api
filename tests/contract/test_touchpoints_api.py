"""Contract tests for recruiter touchpoints (CRUD, filters, clear semantics)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD

TOUCHPOINT_PAYLOAD = {
    "occurredOn": "2026-01-10",
    "occurredAt": "2026-01-10T14:30:00Z",
    "kind": "interview",
    "channel": "video",
    "outcome": "next_steps",
    "company": "Acme",
    "role": "Backend Engineer",
    "salaryMin": 90000,
    "salaryMax": 120000,
    "salaryCurrency": "USD",
    "resumeKind": "tailored",
    "notes": "Strong technical round",
    "tags": ["backend", "remote"],
}


def _create_application(api_client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    job = api_client.post("/api/jobs", json=JOB_PAYLOAD, headers=auth_headers).json()
    response = api_client.post("/api/applications", json={"jobId": job["id"]}, headers=auth_headers)
    app: dict[str, object] = response.json()
    return app


def _create_contact(api_client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    contact: dict[str, object] = api_client.post(
        "/api/contacts", json={"name": "Jane Doe"}, headers=auth_headers
    ).json()
    return contact


def _seed_resume(
    api_client: TestClient, auth_headers: dict[str, str], application_id: object
) -> object:
    """PUT a resume on a still-``saved`` application and return its id."""
    resume_payload = {
        "locale": "en",
        "summary": "Tailored",
        "basics": {"fullName": "Cassio"},
    }
    put = api_client.put(
        f"/api/applications/{application_id}/resume", json=resume_payload, headers=auth_headers
    )
    assert put.status_code == 200, put.text
    resumes = api_client.get("/api/resumes", headers=auth_headers).json()
    return resumes["resumes"][0]["id"]


class TestTouchpoints:
    def test_crud_and_filters(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app = _create_application(api_client, auth_headers)
        contact = _create_contact(api_client, auth_headers)

        payload = {
            **TOUCHPOINT_PAYLOAD,
            "applicationId": app["id"],
            "contactId": contact["id"],
        }
        created = api_client.post("/api/touchpoints", json=payload, headers=auth_headers)
        assert created.status_code == 201, created.text
        touchpoint = created.json()
        assert touchpoint["kind"] == "interview"
        assert touchpoint["occurredOn"] == "2026-01-10"
        assert touchpoint["occurredAt"] == "2026-01-10T14:30:00Z"
        assert touchpoint["tags"] == ["backend", "remote"]
        touchpoint_id = touchpoint["id"]

        fetched = api_client.get(f"/api/touchpoints/{touchpoint_id}", headers=auth_headers)
        assert fetched.status_code == 200
        assert fetched.json()["company"] == "Acme"

        listed = api_client.get(
            "/api/touchpoints",
            params={"kind": "interview", "applicationId": app["id"], "q": "acme"},
            headers=auth_headers,
        )
        assert listed.status_code == 200
        body = listed.json()
        assert body["total"] == 1
        assert body["touchpoints"][0]["id"] == touchpoint_id

        by_contact = api_client.get(
            "/api/touchpoints", params={"contactId": contact["id"]}, headers=auth_headers
        )
        assert by_contact.json()["total"] == 1

    def test_patch_and_delete(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        created = api_client.post("/api/touchpoints", json=TOUCHPOINT_PAYLOAD, headers=auth_headers)
        assert created.status_code == 201, created.text
        touchpoint_id = created.json()["id"]

        patched = api_client.patch(
            f"/api/touchpoints/{touchpoint_id}",
            json={"outcome": "positive", "notes": None, "occurredAt": None},
            headers=auth_headers,
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["outcome"] == "positive"
        assert patched.json()["notes"] is None
        assert patched.json()["occurredAt"] is None

        deleted = api_client.delete(f"/api/touchpoints/{touchpoint_id}", headers=auth_headers)
        assert deleted.status_code == 204
        assert (
            api_client.get(f"/api/touchpoints/{touchpoint_id}", headers=auth_headers).status_code
            == 404
        )

    def test_touchpoints_feed_calendar(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        timed = api_client.post(
            "/api/touchpoints",
            json={
                "occurredOn": "2026-01-10",
                "occurredAt": "2026-01-10T14:30:00Z",
                "kind": "interview",
                "role": "Backend Engineer",
            },
            headers=auth_headers,
        )
        assert timed.status_code == 201
        timed_id = timed.json()["id"]
        all_day = api_client.post(
            "/api/touchpoints",
            json={"occurredOn": "2026-01-12", "kind": "conversation", "company": "Acme"},
            headers=auth_headers,
        )
        assert all_day.status_code == 201
        all_day_id = all_day.json()["id"]

        ics = api_client.get(
            "/api/calendar.ics",
            params={"from": "2026-01-01T00:00:00Z", "to": "2026-02-01T00:00:00Z"},
            headers=auth_headers,
        )
        assert ics.status_code == 200
        body = ics.text
        assert f"UID:touchpoint-{timed_id}@job-tracker" in body
        assert f"UID:touchpoint-{all_day_id}@job-tracker" in body
        assert "DTSTART:20260110T143000Z" in body
        assert "DTSTART;VALUE=DATE:20260112" in body

    def test_minimal_create_defaults(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        created = api_client.post(
            "/api/touchpoints", json={"occurredOn": "2026-02-01"}, headers=auth_headers
        )
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["kind"] == "conversation"
        assert body["occurredAt"] is None
        assert body["channel"] is None
        assert body["contactId"] is None

    def test_validation_errors(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        # missing occurredOn
        assert api_client.post("/api/touchpoints", json={}, headers=auth_headers).status_code == 422
        # naive occurredAt
        assert (
            api_client.post(
                "/api/touchpoints",
                json={"occurredOn": "2026-01-10", "occurredAt": "2026-01-10T14:00:00"},
                headers=auth_headers,
            ).status_code
            == 422
        )
        # salary bound without currency
        assert (
            api_client.post(
                "/api/touchpoints",
                json={"occurredOn": "2026-01-10", "salaryMin": 1000},
                headers=auth_headers,
            ).status_code
            == 422
        )
        # unknown enum
        assert (
            api_client.post(
                "/api/touchpoints",
                json={"occurredOn": "2026-01-10", "kind": "hologram"},
                headers=auth_headers,
            ).status_code
            == 422
        )
        # extra field forbidden
        assert (
            api_client.post(
                "/api/touchpoints",
                json={"occurredOn": "2026-01-10", "surprise": 1},
                headers=auth_headers,
            ).status_code
            == 422
        )

    def test_unknown_refs_return_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post(
            "/api/touchpoints",
            json={"occurredOn": "2026-01-10", "contactId": 9999},
            headers=auth_headers,
        )
        assert response.status_code == 404
        response = api_client.post(
            "/api/touchpoints",
            json={"occurredOn": "2026-01-10", "applicationId": 9999},
            headers=auth_headers,
        )
        assert response.status_code == 404

    def test_resume_must_belong_to_application(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app_a = _create_application(api_client, auth_headers)
        # second application needs a distinct job (one application per job)
        job_b = api_client.post(
            "/api/jobs",
            json={**JOB_PAYLOAD, "url": "https://example.com/jobs/2", "title": "Other"},
            headers=auth_headers,
        ).json()
        app_b = api_client.post(
            "/api/applications", json={"jobId": job_b["id"]}, headers=auth_headers
        ).json()

        resume_id = _seed_resume(api_client, auth_headers, app_a["id"])

        ok = api_client.post(
            "/api/touchpoints",
            json={
                "occurredOn": "2026-01-10",
                "applicationId": app_a["id"],
                "resumeId": resume_id,
            },
            headers=auth_headers,
        )
        assert ok.status_code == 201, ok.text

        bad = api_client.post(
            "/api/touchpoints",
            json={
                "occurredOn": "2026-01-10",
                "applicationId": app_b["id"],
                "resumeId": resume_id,
            },
            headers=auth_headers,
        )
        assert bad.status_code == 422

        # resumeId without applicationId is rejected
        no_app = api_client.post(
            "/api/touchpoints",
            json={"occurredOn": "2026-01-10", "resumeId": resume_id},
            headers=auth_headers,
        )
        assert no_app.status_code == 422

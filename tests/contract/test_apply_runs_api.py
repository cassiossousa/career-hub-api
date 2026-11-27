"""Contract tests for the apply-run queue API."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD


def _create_application(api_client: TestClient, auth_headers: dict[str, str]) -> dict[str, object]:
    job = api_client.post("/api/jobs", json=JOB_PAYLOAD, headers=auth_headers).json()
    response = api_client.post("/api/applications", json={"jobId": job["id"]}, headers=auth_headers)
    app: dict[str, object] = response.json()
    return app


def _enqueue(
    api_client: TestClient, auth_headers: dict[str, str], app_id: object
) -> dict[str, object]:
    response = api_client.post(f"/api/applications/{app_id}/apply", headers=auth_headers)
    assert response.status_code == 201, response.text
    run: dict[str, object] = response.json()
    return run


class TestApplyRuns:
    def test_enqueue_list_get(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app = _create_application(api_client, auth_headers)
        run = _enqueue(api_client, auth_headers, app["id"])

        assert run["applicationId"] == app["id"]
        assert run["status"] == "queued"
        assert run["provider"] in {
            "greenhouse",
            "lever",
            "ashby",
            "workable",
            "smartrecruiters",
            "generic",
            "unknown",
        }
        assert run["attempt"] == 0
        assert run["formFields"] == []
        assert run["proposedAnswers"] == {}
        assert run["artifacts"] == {}
        assert run["createdAt"]
        assert run["updatedAt"]

        listed = api_client.get("/api/apply-runs", headers=auth_headers)
        assert listed.status_code == 200
        body = listed.json()
        assert body["total"] == 1
        assert body["runs"][0]["id"] == run["id"]

        fetched = api_client.get(f"/api/apply-runs/{run['id']}", headers=auth_headers)
        assert fetched.status_code == 200
        assert fetched.json()["status"] == "queued"

    def test_enqueue_conflict_when_active(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _create_application(api_client, auth_headers)
        _enqueue(api_client, auth_headers, app["id"])
        duplicate = api_client.post(f"/api/applications/{app['id']}/apply", headers=auth_headers)
        assert duplicate.status_code == 409
        assert duplicate.json()["error"]["code"] == "conflict"

    def test_enqueue_not_found(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        response = api_client.post("/api/applications/9999/apply", headers=auth_headers)
        assert response.status_code == 404

    def test_enqueue_rejects_non_saved_application(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _create_application(api_client, auth_headers)
        app_id = app["id"]
        # Move the application out of `saved` via the status pipeline.
        moved = api_client.patch(
            f"/api/applications/{app_id}",
            json={"status": "applied"},
            headers=auth_headers,
        )
        assert moved.status_code == 200, moved.text
        response = api_client.post(f"/api/applications/{app_id}/apply", headers=auth_headers)
        assert response.status_code == 409

    def test_list_filters(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app = _create_application(api_client, auth_headers)
        run = _enqueue(api_client, auth_headers, app["id"])

        by_status = api_client.get(
            "/api/apply-runs", params={"status": "queued"}, headers=auth_headers
        )
        assert by_status.json()["total"] == 1

        by_app = api_client.get(
            "/api/apply-runs", params={"applicationId": app["id"]}, headers=auth_headers
        )
        assert by_app.json()["total"] == 1
        assert by_app.json()["runs"][0]["id"] == run["id"]

        empty = api_client.get(
            "/api/apply-runs", params={"status": "submitted"}, headers=auth_headers
        )
        assert empty.json()["total"] == 0

    def test_list_validation_bounds(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        bad_status = api_client.get(
            "/api/apply-runs", params={"status": "bogus"}, headers=auth_headers
        )
        assert bad_status.status_code == 422
        bad_limit = api_client.get("/api/apply-runs", params={"limit": 0}, headers=auth_headers)
        assert bad_limit.status_code == 422
        # `submitting` was retired — submission is manual (ADR 0032).
        legacy_status = api_client.get(
            "/api/apply-runs", params={"status": "submitting"}, headers=auth_headers
        )
        assert legacy_status.status_code == 422

    def test_get_not_found(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        assert api_client.get("/api/apply-runs/9999", headers=auth_headers).status_code == 404

    def test_review_invalid_transition(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _create_application(api_client, auth_headers)
        run = _enqueue(api_client, auth_headers, app["id"])
        # `queued` has no review edges — only the worker may advance it.
        approved = api_client.patch(
            f"/api/apply-runs/{run['id']}",
            json={"action": "approve"},
            headers=auth_headers,
        )
        assert approved.status_code == 409

    def test_mark_submitted_requires_approved(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        """Failsafe: `submitted` is only reachable via approve -> mark_submitted."""
        app = _create_application(api_client, auth_headers)
        run = _enqueue(api_client, auth_headers, app["id"])
        response = api_client.patch(
            f"/api/apply-runs/{run['id']}",
            json={"action": "mark_submitted"},
            headers=auth_headers,
        )
        assert response.status_code == 409

    def test_review_validation(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app = _create_application(api_client, auth_headers)
        run = _enqueue(api_client, auth_headers, app["id"])
        bad_action = api_client.patch(
            f"/api/apply-runs/{run['id']}",
            json={"action": "explode"},
            headers=auth_headers,
        )
        assert bad_action.status_code == 422
        extra_field = api_client.patch(
            f"/api/apply-runs/{run['id']}",
            json={"action": "reject", "extra": 1},
            headers=auth_headers,
        )
        assert extra_field.status_code == 422
        missing_body = api_client.patch(
            f"/api/apply-runs/{run['id']}", json={}, headers=auth_headers
        )
        assert missing_body.status_code == 422
        missing_run = api_client.patch(
            "/api/apply-runs/9999", json={"action": "reject"}, headers=auth_headers
        )
        assert missing_run.status_code == 404

    def test_redraft_not_found(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        response = api_client.post("/api/apply-runs/9999/redraft", headers=auth_headers)
        assert response.status_code == 404

    def test_redraft_rejects_queued_run(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _create_application(api_client, auth_headers)
        run = _enqueue(api_client, auth_headers, app["id"])
        # `queued` is worker-owned — redraft is only for review states.
        response = api_client.post(f"/api/apply-runs/{run['id']}/redraft", headers=auth_headers)
        assert response.status_code == 409

    def test_redraft_field_key_body(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        ok = api_client.post(
            "/api/apply-runs/9999/redraft",
            json={"fieldKey": "essay"},
            headers=auth_headers,
        )
        assert ok.status_code == 404
        bad_type = api_client.post(
            "/api/apply-runs/9999/redraft",
            json={"fieldKey": 123},
            headers=auth_headers,
        )
        assert bad_type.status_code == 422

    def test_redraft_path_validation(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post("/api/apply-runs/0/redraft", headers=auth_headers)
        assert response.status_code == 422

    def test_artifact_not_found(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app = _create_application(api_client, auth_headers)
        run = _enqueue(api_client, auth_headers, app["id"])
        response = api_client.get(
            f"/api/apply-runs/{run['id']}/artifacts/resume.txt", headers=auth_headers
        )
        assert response.status_code == 404
        bad_name = api_client.get(
            f"/api/apply-runs/{run['id']}/artifacts/bad%20name", headers=auth_headers
        )
        assert bad_name.status_code == 422

    def test_requires_auth(self, api_client: TestClient) -> None:
        assert api_client.get("/api/apply-runs").status_code == 401
        assert api_client.post("/api/applications/1/apply").status_code == 401
        assert api_client.post("/api/apply-runs/1/redraft").status_code == 401

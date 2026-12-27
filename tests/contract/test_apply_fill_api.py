"""Contract tests for the apply-run browser-fill endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import create_application, enqueue_apply


class TestApplyFill:
    def test_fill_plan_shape_on_queued_run(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        """fill-plan is readable in any status; unknown providers fall back
        to the job URL and slots resolve from facts/basics."""
        app = create_application(api_client, auth_headers)
        run = enqueue_apply(api_client, auth_headers, app["id"])

        response = api_client.get(f"/api/apply-runs/{run['id']}/fill-plan", headers=auth_headers)
        assert response.status_code == 200, response.text
        plan = response.json()
        assert plan["run"]["id"] == run["id"]
        assert plan["applyUrl"] == "https://example.com/jobs/1"
        assert isinstance(plan["slots"], dict)

    def test_fill_plan_not_found(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.get("/api/apply-runs/9999/fill-plan", headers=auth_headers)
        assert response.status_code == 404

    def test_fill_claim_accepts_queued_run(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        """The extension may claim directly from ``queued`` - the
        inspection/review pipeline is not a prerequisite for browser fill."""
        app = create_application(api_client, auth_headers)
        run = enqueue_apply(api_client, auth_headers, app["id"])
        response = api_client.post(f"/api/apply-runs/{run['id']}/fill-claim", headers=auth_headers)
        assert response.status_code == 200, response.text
        assert response.json()["run"]["status"] == "filling"

    def test_fill_claim_rejects_terminal_run(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = create_application(api_client, auth_headers)
        run = enqueue_apply(api_client, auth_headers, app["id"])
        api_client.post(f"/api/apply-runs/{run['id']}/fill-claim", headers=auth_headers)
        api_client.post(
            f"/api/apply-runs/{run['id']}/fill-report",
            json={"done": True},
            headers=auth_headers,
        )
        response = api_client.post(f"/api/apply-runs/{run['id']}/fill-claim", headers=auth_headers)
        assert response.status_code == 409

    def test_fill_report_rejects_queued_run(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = create_application(api_client, auth_headers)
        run = enqueue_apply(api_client, auth_headers, app["id"])
        response = api_client.post(
            f"/api/apply-runs/{run['id']}/fill-report",
            json={"done": True},
            headers=auth_headers,
        )
        assert response.status_code == 409

    def test_fill_report_validation(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = create_application(api_client, auth_headers)
        run = enqueue_apply(api_client, auth_headers, app["id"])
        bad = api_client.post(
            f"/api/apply-runs/{run['id']}/fill-report",
            json={"done": True, "pageCount": 101},
            headers=auth_headers,
        )
        assert bad.status_code == 422
        extra = api_client.post(
            f"/api/apply-runs/{run['id']}/fill-report",
            json={"done": True, "surprise": 1},
            headers=auth_headers,
        )
        assert extra.status_code == 422

    def test_fill_endpoints_require_auth(self, api_client: TestClient) -> None:
        assert api_client.get("/api/apply-runs/1/fill-plan").status_code == 401
        assert api_client.post("/api/apply-runs/1/fill-claim").status_code == 401
        assert api_client.post("/api/apply-runs/1/fill-report", json={}).status_code == 401

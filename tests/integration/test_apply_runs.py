"""Integration tests: apply-run queue API against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from tests.integration.conftest import QueryCounter
from tests.integration.payloads import PORTFOLIO_PAYLOAD, create_job

pytestmark = pytest.mark.integration


def _application(client: TestClient, headers: dict[str, str]) -> dict[str, object]:
    client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=headers)
    job = create_job(client, headers, url="https://boards.greenhouse.io/acme/jobs/1")
    response = client.post("/api/applications", json={"jobId": job["id"]}, headers=headers)
    assert response.status_code == 201, response.text
    app: dict[str, object] = response.json()
    return app


class TestApplyRunsPersistence:
    def test_enqueue_persists_and_lists(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _application(integration_client, auth_headers)
        created = integration_client.post(
            f"/api/applications/{app['id']}/apply", headers=auth_headers
        )
        assert created.status_code == 201, created.text
        run = created.json()
        assert run["status"] == "queued"
        assert run["provider"] == "greenhouse"

        fetched = integration_client.get(f"/api/apply-runs/{run['id']}", headers=auth_headers)
        assert fetched.status_code == 200
        assert fetched.json()["id"] == run["id"]

        listed = integration_client.get(
            "/api/apply-runs", params={"status": "queued"}, headers=auth_headers
        )
        assert listed.json()["total"] == 1

    def test_enqueue_writes_application_event(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _application(integration_client, auth_headers)
        created = integration_client.post(
            f"/api/applications/{app['id']}/apply", headers=auth_headers
        )
        assert created.status_code == 201
        events = integration_client.get(
            f"/api/applications/{app['id']}/events", headers=auth_headers
        )
        kinds = [event["kind"] for event in events.json()["events"]]
        assert "apply_enqueued" in kinds

    def test_duplicate_active_run_conflicts(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _application(integration_client, auth_headers)
        first = integration_client.post(
            f"/api/applications/{app['id']}/apply", headers=auth_headers
        )
        assert first.status_code == 201
        second = integration_client.post(
            f"/api/applications/{app['id']}/apply", headers=auth_headers
        )
        assert second.status_code == 409

    def test_partial_unique_index_blocks_second_active_run(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        db_connection: tuple[Connection, QueryCounter],
    ) -> None:
        """The DB partial unique index is the backstop for the service check."""
        app = _application(integration_client, auth_headers)
        created = integration_client.post(
            f"/api/applications/{app['id']}/apply", headers=auth_headers
        )
        assert created.status_code == 201
        run = created.json()

        connection = db_connection[0]
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(
                text(
                    "INSERT INTO apply_runs"
                    " (application_id, job_id, status, provider)"
                    " VALUES (:app_id, :job_id, 'queued', 'unknown')"
                ),
                {"app_id": app["id"], "job_id": run["jobId"]},
            )

        # A terminal-status row for the same application is allowed.
        with connection.begin_nested():
            connection.execute(
                text("UPDATE apply_runs SET status = 'skipped' WHERE id = :run_id"),
                {"run_id": run["id"]},
            )
            connection.execute(
                text(
                    "INSERT INTO apply_runs"
                    " (application_id, job_id, status, provider)"
                    " VALUES (:app_id, :job_id, 'queued', 'unknown')"
                ),
                {"app_id": app["id"], "job_id": run["jobId"]},
            )

    def test_review_rejects_queued_run(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _application(integration_client, auth_headers)
        created = integration_client.post(
            f"/api/applications/{app['id']}/apply", headers=auth_headers
        )
        run_id = created.json()["id"]
        response = integration_client.patch(
            f"/api/apply-runs/{run_id}",
            json={"action": "approve"},
            headers=auth_headers,
        )
        assert response.status_code == 409

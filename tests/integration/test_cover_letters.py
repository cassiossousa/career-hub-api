"""Integration tests: cover letters against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import QueryCounter
from tests.integration.payloads import PORTFOLIO_PAYLOAD, create_job

pytestmark = pytest.mark.integration


class TestCoverLetters:
    def test_upsert_and_delete(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        integration_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        job = create_job(integration_client, auth_headers)
        app = integration_client.post(
            "/api/applications", json={"jobId": job["id"]}, headers=auth_headers
        ).json()

        first = integration_client.put(
            f"/api/applications/{app['id']}/cover-letter",
            json={"locale": "en", "subject": "Hello", "bodyText": "First draft."},
            headers=auth_headers,
        )
        assert first.status_code == 200, first.text

        query_counter.count = 0
        fetched = integration_client.get(
            f"/api/applications/{app['id']}/cover-letter", headers=auth_headers
        )
        assert fetched.status_code == 200
        assert fetched.json()["bodyText"] == "First draft."
        assert query_counter.count <= 2

        second = integration_client.put(
            f"/api/applications/{app['id']}/cover-letter",
            json={"locale": "en", "bodyText": "Second draft."},
            headers=auth_headers,
        )
        assert second.status_code == 200
        assert second.json()["id"] == first.json()["id"]
        assert second.json()["subject"] is None

        deleted = integration_client.delete(
            f"/api/applications/{app['id']}/cover-letter", headers=auth_headers
        )
        assert deleted.status_code == 204
        assert (
            integration_client.get(
                f"/api/applications/{app['id']}/cover-letter", headers=auth_headers
            ).status_code
            == 404
        )

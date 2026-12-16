"""Integration tests: filter presets against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

PRESET = {
    "name": "remote-senior",
    "scope": "jobs",
    "payload": {"remoteOnly": True, "level": "senior", "tag": ["remote"]},
}


class TestFilterPresets:
    def test_crud_roundtrip(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        created = integration_client.post("/api/filter-presets", json=PRESET, headers=auth_headers)
        assert created.status_code == 201, created.text
        preset = created.json()
        assert preset["name"] == "remote-senior"
        assert preset["scope"] == "jobs"
        assert preset["payload"] == PRESET["payload"]

        fetched = integration_client.get(
            f"/api/filter-presets/{preset['id']}", headers=auth_headers
        )
        assert fetched.status_code == 200
        assert fetched.json()["name"] == "remote-senior"

        patched = integration_client.patch(
            f"/api/filter-presets/{preset['id']}",
            json={"payload": {"remoteOnly": False}, "scope": "jobs"},
            headers=auth_headers,
        )
        assert patched.status_code == 200
        assert patched.json()["payload"] == {"remoteOnly": False}

        listed = integration_client.get("/api/filter-presets", headers=auth_headers)
        assert listed.status_code == 200
        assert listed.json()["total"] == 1

        deleted = integration_client.delete(
            f"/api/filter-presets/{preset['id']}", headers=auth_headers
        )
        assert deleted.status_code == 204
        gone = integration_client.get(f"/api/filter-presets/{preset['id']}", headers=auth_headers)
        assert gone.status_code == 404

    def test_duplicate_name_conflicts(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        first = integration_client.post("/api/filter-presets", json=PRESET, headers=auth_headers)
        assert first.status_code == 201
        second = integration_client.post("/api/filter-presets", json=PRESET, headers=auth_headers)
        assert second.status_code == 409

    def test_invalid_payload_rejected(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        bad = integration_client.post(
            "/api/filter-presets",
            json={
                "name": "bad",
                "scope": "applications",
                "payload": {"remoteOnly": True},
            },
            headers=auth_headers,
        )
        assert bad.status_code == 422

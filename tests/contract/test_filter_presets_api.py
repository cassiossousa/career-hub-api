"""Contract tests for saved filter presets + job tags."""

from __future__ import annotations

from fastapi.testclient import TestClient

AUTH = {"Authorization": "Bearer test-api-key-0123456789abcdef0123456789"}

PRESET_PAYLOAD = {
    "name": "remote-senior",
    "scope": "jobs",
    "payload": {"remoteOnly": True, "level": "senior"},
}


def test_create_and_list_filter_preset(api_client: TestClient) -> None:
    created = api_client.post("/api/filter-presets", json=PRESET_PAYLOAD, headers=AUTH)
    assert created.status_code == 201
    body = created.json()
    assert body["name"] == "remote-senior"
    assert body["scope"] == "jobs"
    assert body["payload"] == {"remoteOnly": True, "level": "senior"}
    assert body["id"] > 0

    listing = api_client.get("/api/filter-presets", headers=AUTH)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1


def test_get_patch_delete_filter_preset(api_client: TestClient) -> None:
    created = api_client.post("/api/filter-presets", json=PRESET_PAYLOAD, headers=AUTH)
    preset_id = created.json()["id"]

    fetched = api_client.get(f"/api/filter-presets/{preset_id}", headers=AUTH)
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "remote-senior"

    patched = api_client.patch(
        f"/api/filter-presets/{preset_id}",
        json={"name": "remote-senior-v2"},
        headers=AUTH,
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "remote-senior-v2"

    deleted = api_client.delete(f"/api/filter-presets/{preset_id}", headers=AUTH)
    assert deleted.status_code == 204
    assert api_client.get(f"/api/filter-presets/{preset_id}", headers=AUTH).status_code == 404


def test_filter_preset_validation_errors(api_client: TestClient) -> None:
    bad_scope_key = api_client.post(
        "/api/filter-presets",
        json={"name": "x", "scope": "jobs", "payload": {"status": "applied"}},
        headers=AUTH,
    )
    assert bad_scope_key.status_code == 422

    bad_scope = api_client.post(
        "/api/filter-presets",
        json={"name": "x", "scope": "bogus", "payload": {}},
        headers=AUTH,
    )
    assert bad_scope.status_code == 422


def test_filter_preset_duplicate_name_conflicts(api_client: TestClient) -> None:
    first = api_client.post("/api/filter-presets", json=PRESET_PAYLOAD, headers=AUTH)
    assert first.status_code == 201
    second = api_client.post("/api/filter-presets", json=PRESET_PAYLOAD, headers=AUTH)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "conflict"


def test_filter_preset_requires_auth(api_client: TestClient) -> None:
    assert api_client.get("/api/filter-presets").status_code == 401
    assert api_client.post("/api/filter-presets", json=PRESET_PAYLOAD).status_code == 401


def test_job_create_patch_and_tag_filter(api_client: TestClient) -> None:
    payload = {
        "source": "manual",
        "url": "https://example.com/jobs/tagged",
        "title": "Tagged Job",
        "company": "Acme",
        "location": "Salvador",
        "area": "backend",
        "level": "junior",
        "tags": ["Remote", "backend-team"],
    }
    created = api_client.post("/api/jobs", json=payload, headers=AUTH)
    assert created.status_code == 201
    assert created.json()["tags"] == ["backend-team", "remote"]
    job_id = created.json()["id"]

    patched = api_client.patch(f"/api/jobs/{job_id}", json={"tags": ["priority"]}, headers=AUTH)
    assert patched.status_code == 200
    assert patched.json()["tags"] == ["priority"]

    filtered = api_client.get("/api/jobs?tag=priority", headers=AUTH)
    assert filtered.status_code == 200
    body = filtered.json()
    assert body["total"] == 1
    assert body["jobs"][0]["id"] == job_id

    empty = api_client.get("/api/jobs?tag=nonexistent", headers=AUTH)
    assert empty.json()["total"] == 0


def test_job_tags_default_empty(api_client: TestClient) -> None:
    listing = api_client.get("/api/jobs", headers=AUTH)
    assert listing.status_code == 200
    assert listing.json()["jobs"][0]["tags"] == []


def test_job_tag_filter_rejects_invalid_slug(api_client: TestClient) -> None:
    response = api_client.get("/api/jobs?tag=INVALID!!", headers=AUTH)
    assert response.status_code == 422

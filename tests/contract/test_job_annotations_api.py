"""Contract tests for job annotations: favorite, discard/restore, notes."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD


def _create_job(client: TestClient, headers: dict[str, str]) -> dict[str, object]:
    response = client.post("/api/jobs", json=JOB_PAYLOAD, headers=headers)
    assert response.status_code == 201
    job: dict[str, object] = response.json()
    return job


def _job_ids(client: TestClient, headers: dict[str, str], **params: str) -> list[object]:
    response = client.get("/api/jobs", params=params, headers=headers)
    assert response.status_code == 200
    return [job["id"] for job in response.json()["jobs"]]


class TestFavorite:
    def test_put_and_delete_toggle_is_favorite(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = _create_job(api_client, auth_headers)
        job_id = job["id"]

        favorited = api_client.put(f"/api/jobs/{job_id}/favorite", headers=auth_headers)
        assert favorited.status_code == 200
        assert favorited.json()["isFavorite"] is True
        assert job_id in _job_ids(api_client, auth_headers, favorite="true")

        unfavorited = api_client.delete(f"/api/jobs/{job_id}/favorite", headers=auth_headers)
        assert unfavorited.status_code == 200
        assert unfavorited.json()["isFavorite"] is False
        assert job_id not in _job_ids(api_client, auth_headers, favorite="true")

    def test_favorite_unknown_job_is_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.put("/api/jobs/9999/favorite", headers=auth_headers)
        assert response.status_code == 404


class TestDiscard:
    def test_discard_hides_job_until_restored(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = _create_job(api_client, auth_headers)
        job_id = job["id"]

        discarded = api_client.post(f"/api/jobs/{job_id}/discard", headers=auth_headers)
        assert discarded.status_code == 200
        assert discarded.json()["discardedAt"] is not None
        assert job_id not in _job_ids(api_client, auth_headers)
        assert job_id in _job_ids(api_client, auth_headers, discarded="only")
        assert job_id in _job_ids(api_client, auth_headers, discarded="include")

        restored = api_client.post(f"/api/jobs/{job_id}/restore", headers=auth_headers)
        assert restored.status_code == 200
        assert restored.json()["discardedAt"] is None
        assert job_id in _job_ids(api_client, auth_headers)

    def test_discard_unknown_job_is_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post("/api/jobs/9999/discard", headers=auth_headers)
        assert response.status_code == 404


class TestNotes:
    def test_note_crud_round_trip(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = _create_job(api_client, auth_headers)
        job_id = job["id"]

        created = api_client.post(
            f"/api/jobs/{job_id}/notes", json={"body": "Ask about on-call"}, headers=auth_headers
        )
        assert created.status_code == 201
        note = created.json()
        assert note["jobId"] == job_id
        assert note["body"] == "Ask about on-call"
        assert note["createdAt"] is not None

        listed = api_client.get(f"/api/jobs/{job_id}/notes", headers=auth_headers)
        assert listed.status_code == 200
        assert [n["id"] for n in listed.json()["notes"]] == [note["id"]]

        deleted = api_client.delete(f"/api/notes/{note['id']}", headers=auth_headers)
        assert deleted.status_code == 204
        assert (
            api_client.get(f"/api/jobs/{job_id}/notes", headers=auth_headers).json()["notes"] == []
        )

    def test_note_on_unknown_job_is_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post(
            "/api/jobs/9999/notes", json={"body": "hi"}, headers=auth_headers
        )
        assert response.status_code == 404

    def test_blank_note_body_is_rejected(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = _create_job(api_client, auth_headers)
        response = api_client.post(
            f"/api/jobs/{job['id']}/notes", json={"body": "   "}, headers=auth_headers
        )
        assert response.status_code == 422

    def test_delete_unknown_note_is_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.delete("/api/notes/9999", headers=auth_headers)
        assert response.status_code == 404

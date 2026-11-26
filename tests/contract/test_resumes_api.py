"""Contract tests for resume endpoints (validation, lock-on-submit, errors)."""

from __future__ import annotations

from fastapi.testclient import TestClient

RESUME_PAYLOAD: dict[str, object] = {
    "locale": "en",
    "summary": "Backend developer focused on APIs",
    "basics": {
        "fullName": "Cassio",
        "headline": "Backend developer",
        "subtitle": "Builds APIs",
        "location": "Brazil",
        "links": [{"kind": "email", "url": "mailto:c@x.com"}],
    },
    "experience": [
        {
            "company": "Acme",
            "role": "Software Engineer",
            "start": "2023-01",
            "bullets": [{"text": "Built APIs", "skills": ["Python"]}],
        }
    ],
    "education": [
        {
            "institution": "UFBA",
            "degree": "BSc Computer Science",
            "start": "2019-03",
            "end": "2023-12",
        }
    ],
    "certifications": [{"name": "AWS SA", "issuer": "Amazon", "year": 2024}],
    "languages": [{"name": "Portuguese", "proficiency": "native"}],
}


def _create_application(client: TestClient, headers: dict[str, str]) -> dict[str, object]:
    created = client.post("/api/applications", json={"jobId": 1}, headers=headers)
    assert created.status_code == 201, created.text
    result: dict[str, object] = created.json()
    return result


class TestResumeLifecycle:
    def test_put_get_and_lock_on_submit(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _create_application(api_client, auth_headers)
        app_id = app["id"]

        put = api_client.put(
            f"/api/applications/{app_id}/resume", json=RESUME_PAYLOAD, headers=auth_headers
        )
        assert put.status_code == 200, put.text
        resume = put.json()
        assert resume["applicationId"] == app_id
        assert resume["locale"] == "en"
        assert resume["summary"] == "Backend developer focused on APIs"
        assert resume["submittedAt"] is None
        assert resume["education"][0]["institution"] == "UFBA"

        # editable while saved
        edited = api_client.put(
            f"/api/applications/{app_id}/resume",
            json={**RESUME_PAYLOAD, "summary": "v2"},
            headers=auth_headers,
        )
        assert edited.status_code == 200
        assert edited.json()["summary"] == "v2"

        # submit the application -> resume freezes
        moved = api_client.patch(
            f"/api/applications/{app_id}",
            json={"status": "applied"},
            headers=auth_headers,
        )
        assert moved.status_code == 200

        locked = api_client.put(
            f"/api/applications/{app_id}/resume", json=RESUME_PAYLOAD, headers=auth_headers
        )
        assert locked.status_code == 409
        assert locked.json()["error"]["code"] == "resume_locked"

        # the submitted document is still readable — "what did I send?"
        got = api_client.get(f"/api/applications/{app_id}/resume", headers=auth_headers)
        assert got.status_code == 200
        assert got.json()["submittedAt"] is not None
        assert got.json()["summary"] == "v2"

    def test_present_flag_roundtrip_and_legacy_inference(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _create_application(api_client, auth_headers)

        # Explicit present=true with no end date is stored and returned.
        ongoing = api_client.put(
            f"/api/applications/{app['id']}/resume",
            json={
                **RESUME_PAYLOAD,
                "experience": [
                    {
                        "company": "Acme",
                        "role": "Dev",
                        "start": "2021-03",
                        "present": True,
                    }
                ],
            },
            headers=auth_headers,
        )
        assert ongoing.status_code == 200, ongoing.text
        assert ongoing.json()["experience"][0]["present"] is True

        # present=true together with an end date is contradictory -> 422.
        contradictory = api_client.put(
            f"/api/applications/{app['id']}/resume",
            json={
                **RESUME_PAYLOAD,
                "experience": [
                    {
                        "company": "Acme",
                        "role": "Dev",
                        "start": "2019-01",
                        "end": "2021-02",
                        "present": True,
                    }
                ],
            },
            headers=auth_headers,
        )
        assert contradictory.status_code == 422

        # Legacy payloads omit ``present``; end=null still resolves to ongoing.
        legacy = api_client.put(
            f"/api/applications/{app['id']}/resume",
            json=RESUME_PAYLOAD,
            headers=auth_headers,
        )
        assert legacy.status_code == 200, legacy.text
        assert legacy.json()["experience"][0]["present"] is True

        # Explicit present=false is honored even with end=null.
        unset = api_client.put(
            f"/api/applications/{app['id']}/resume",
            json={
                **RESUME_PAYLOAD,
                "experience": [
                    {
                        "company": "Acme",
                        "role": "Dev",
                        "start": "2021-03",
                        "present": False,
                    }
                ],
            },
            headers=auth_headers,
        )
        assert unset.status_code == 200, unset.text
        assert unset.json()["experience"][0]["present"] is False

    def test_standalone_endpoints(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _create_application(api_client, auth_headers)

        created = api_client.post(
            "/api/resumes",
            json={**RESUME_PAYLOAD, "applicationId": app["id"]},
            headers=auth_headers,
        )
        assert created.status_code == 201, created.text
        resume = created.json()
        resume_id = resume["id"]

        duplicate = api_client.post(
            "/api/resumes",
            json={**RESUME_PAYLOAD, "applicationId": app["id"]},
            headers=auth_headers,
        )
        assert duplicate.status_code == 409

        fetched = api_client.get(f"/api/resumes/{resume_id}", headers=auth_headers)
        assert fetched.status_code == 200
        assert fetched.json()["basics"]["fullName"] == "Cassio"

        replaced = api_client.put(
            f"/api/resumes/{resume_id}",
            json={**RESUME_PAYLOAD, "summary": "standalone v2"},
            headers=auth_headers,
        )
        assert replaced.status_code == 200
        assert replaced.json()["summary"] == "standalone v2"

        listed = api_client.get("/api/resumes", headers=auth_headers)
        assert listed.json()["total"] == 1

    def test_first_resume_on_already_submitted_app_is_stamped(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app = _create_application(api_client, auth_headers)
        api_client.patch(
            f"/api/applications/{app['id']}",
            json={"status": "applied"},
            headers=auth_headers,
        )
        put = api_client.put(
            f"/api/applications/{app['id']}/resume", json=RESUME_PAYLOAD, headers=auth_headers
        )
        assert put.status_code == 200
        assert put.json()["submittedAt"] is not None


class TestResumeErrors:
    def test_missing_application_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        assert (
            api_client.put(
                "/api/applications/9999/resume", json=RESUME_PAYLOAD, headers=auth_headers
            ).status_code
            == 404
        )
        assert (
            api_client.get("/api/applications/9999/resume", headers=auth_headers).status_code == 404
        )
        assert (
            api_client.post(
                "/api/resumes",
                json={**RESUME_PAYLOAD, "applicationId": 9999},
                headers=auth_headers,
            ).status_code
            == 404
        )

    def test_missing_resume_404(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app = _create_application(api_client, auth_headers)
        assert (
            api_client.get(
                f"/api/applications/{app['id']}/resume", headers=auth_headers
            ).status_code
            == 404
        )
        assert api_client.get("/api/resumes/9999", headers=auth_headers).status_code == 404
        assert (
            api_client.put(
                "/api/resumes/9999", json=RESUME_PAYLOAD, headers=auth_headers
            ).status_code
            == 404
        )

    def test_validation_422(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app = _create_application(api_client, auth_headers)
        # missing required summary
        no_summary = {k: v for k, v in RESUME_PAYLOAD.items() if k != "summary"}
        assert (
            api_client.put(
                f"/api/applications/{app['id']}/resume", json=no_summary, headers=auth_headers
            ).status_code
            == 422
        )
        # bad education month
        bad_month = {
            **RESUME_PAYLOAD,
            "education": [{"institution": "X", "degree": "D", "start": "2019-13"}],
        }
        assert (
            api_client.put(
                f"/api/applications/{app['id']}/resume", json=bad_month, headers=auth_headers
            ).status_code
            == 422
        )
        # extra field rejected
        assert (
            api_client.put(
                f"/api/applications/{app['id']}/resume",
                json={**RESUME_PAYLOAD, "bogus": 1},
                headers=auth_headers,
            ).status_code
            == 422
        )
        # certification year out of bounds
        bad_year = {
            **RESUME_PAYLOAD,
            "certifications": [{"name": "X", "year": 1700}],
        }
        assert (
            api_client.put(
                f"/api/applications/{app['id']}/resume", json=bad_year, headers=auth_headers
            ).status_code
            == 422
        )

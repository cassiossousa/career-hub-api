"""ATS adapter tests via MockTransport (no sockets)."""

from __future__ import annotations

import httpx
import pytest

from job_tracker_api.domain.apply_forms import (
    ApplyFormFieldKind,
    ApplyProvider,
    AtsFile,
    AtsSubmitResult,
)
from job_tracker_api.domain.apply_runs import AtsFetchError, AtsUnsupportedError
from job_tracker_api.infrastructure.ats import greenhouse
from job_tracker_api.infrastructure.ats.gateway import HttpAtsGateway
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient

JOB_URL = "https://boards.greenhouse.io/acme/jobs/12345"
API_URL = "https://boards-api.greenhouse.io/v1/boards/acme/jobs/12345"

QUESTIONS_PAYLOAD = {
    "id": 12345,
    "title": "Engineer",
    "questions": [
        {
            "label": "Email",
            "required": True,
            "fields": [{"name": "email", "type": "input_text", "values": []}],
        },
        {
            "label": "Resume",
            "required": True,
            "fields": [{"name": "resume", "type": "input_file", "values": []}],
        },
        {
            "label": "Authorized to work?",
            "required": False,
            "fields": [
                {
                    "name": "work_auth",
                    "type": "multi_value_single_select",
                    "values": [{"label": "Yes"}, {"label": "No"}],
                }
            ],
        },
        {
            "label": "Why us?",
            "required": False,
            "fields": [{"name": "why", "type": "textarea", "values": []}],
        },
        "not-a-dict-question",
        {"label": "No fields question", "required": True, "fields": []},
    ],
}


def _client(responses: list[httpx.Response], calls: list[httpx.Request]) -> PoliteHttpClient:
    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return responses.pop(0)

    return PoliteHttpClient(
        min_interval_seconds=0,
        sleep=lambda _s: None,
        transport=httpx.MockTransport(handle),
    )


class TestJobCoords:
    def test_extracts_board_and_id(self) -> None:
        assert greenhouse.job_coords(JOB_URL) == ("acme", "12345")

    def test_eu_host(self) -> None:
        url = "https://boards.eu.greenhouse.io/acme/jobs/99"
        assert greenhouse.job_coords(url) == ("acme", "99")

    def test_rejects_non_greenhouse(self) -> None:
        with pytest.raises(AtsUnsupportedError):
            greenhouse.job_coords("https://jobs.lever.co/acme/123")

    def test_rejects_bad_path(self) -> None:
        with pytest.raises(AtsUnsupportedError):
            greenhouse.job_coords("https://boards.greenhouse.io/acme")


class TestInspect:
    def test_maps_questions_to_fields(self) -> None:
        calls: list[httpx.Request] = []
        client = _client([httpx.Response(200, json=QUESTIONS_PAYLOAD)], calls)
        try:
            inspection = greenhouse.inspect(client, JOB_URL)
        finally:
            client.close()

        assert inspection.fields[0].key == "email"
        assert inspection.fields[0].kind is ApplyFormFieldKind.TEXT
        assert inspection.fields[0].required is True
        assert inspection.fields[1].kind is ApplyFormFieldKind.FILE
        select = inspection.fields[2]
        assert select.kind is ApplyFormFieldKind.SELECT
        assert select.options == ("Yes", "No")
        assert inspection.fields[3].kind is ApplyFormFieldKind.TEXTAREA
        # The dict question with no fields becomes a question_N text field.
        last = inspection.fields[-1]
        assert last.key.startswith("question_")
        assert last.kind is ApplyFormFieldKind.TEXT

    def test_requests_questions_flag(self) -> None:
        calls: list[httpx.Request] = []
        client = _client([httpx.Response(200, json={})], calls)
        try:
            greenhouse.inspect(client, JOB_URL)
        finally:
            client.close()
        api_call = next(c for c in calls if c.url.path == "/v1/boards/acme/jobs/12345")
        assert api_call.url.params.get("questions") == "true"
        assert api_call.url.path == "/v1/boards/acme/jobs/12345"

    def test_fetch_error_wraps(self) -> None:
        calls: list[httpx.Request] = []
        client = _client([httpx.Response(500)], calls)
        try:
            with pytest.raises(AtsFetchError, match="greenhouse inspect failed"):
                greenhouse.inspect(client, JOB_URL)
        finally:
            client.close()

    def test_non_object_payload(self) -> None:
        calls: list[httpx.Request] = []
        client = _client([httpx.Response(200, json=[1, 2])], calls)
        try:
            with pytest.raises(AtsFetchError):
                greenhouse.inspect(client, JOB_URL)
        finally:
            client.close()


class TestSubmit:
    def test_posts_multipart_and_returns_confirmation(self) -> None:
        calls: list[httpx.Request] = []
        client = _client([httpx.Response(200, json={"message": "Application submitted"})], calls)
        try:
            result = greenhouse.submit(
                client,
                JOB_URL,
                answers={"email": "a@b.c", "resume": "resume.pdf"},
                files={
                    "resume.pdf": AtsFile(
                        filename="resume.pdf",
                        content_type="application/pdf",
                        data=b"%PDF-fake",
                    )
                },
            )
        finally:
            client.close()

        assert isinstance(result, AtsSubmitResult)
        assert result.submitted is True
        assert result.confirmation == "Application submitted"
        post = next(c for c in calls if c.method == "POST")
        body = post.content
        assert b'name="email"' in body
        assert b"a@b.c" in body
        assert b"%PDF-fake" in body

    def test_file_answer_matching_filename_becomes_file_part(self) -> None:
        calls: list[httpx.Request] = []
        client = _client([httpx.Response(200, json={})], calls)
        try:
            greenhouse.submit(
                client,
                JOB_URL,
                answers={"cover": "cover.pdf"},
                files={
                    "cover.pdf": AtsFile(
                        filename="cover.pdf",
                        content_type="application/pdf",
                        data=b"cover-bytes",
                    )
                },
            )
        finally:
            client.close()
        post = next(c for c in calls if c.method == "POST")
        assert b"cover-bytes" in post.content
        # The filename value itself must not appear as a text field.
        assert b'name="cover"\r\n\r\ncover.pdf' not in post.content

    def test_fetch_error_wraps(self) -> None:
        calls: list[httpx.Request] = []
        client = _client([httpx.Response(500)], calls)
        try:
            with pytest.raises(AtsFetchError, match="greenhouse submit failed"):
                greenhouse.submit(client, JOB_URL, answers={}, files={})
        finally:
            client.close()

    def test_plain_text_confirmation_fallback(self) -> None:
        calls: list[httpx.Request] = []
        client = _client([httpx.Response(200, text="ok")], calls)
        try:
            result = greenhouse.submit(client, JOB_URL, answers={}, files={})
        finally:
            client.close()
        assert result.confirmation == "HTTP 200"


class TestGatewayDispatch:
    """HttpAtsGateway routes providers and refuses unsupported ones."""

    def test_greenhouse_routes_to_adapter(self) -> None:
        calls: list[httpx.Request] = []

        def handle(request: httpx.Request) -> httpx.Response:
            calls.append(request)
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            return httpx.Response(200, json={"questions": []})

        gateway = HttpAtsGateway(
            PoliteHttpClient(
                min_interval_seconds=0,
                sleep=lambda _s: None,
                transport=httpx.MockTransport(handle),
            )
        )
        inspection = gateway.inspect(ApplyProvider.GREENHOUSE, JOB_URL)
        assert inspection.fields == ()
        assert any("boards-api" in str(c.url) for c in calls)

    def test_unsupported_provider_raises(self) -> None:
        gateway = HttpAtsGateway(
            PoliteHttpClient(
                min_interval_seconds=0,
                sleep=lambda _s: None,
                transport=httpx.MockTransport(lambda _r: httpx.Response(404)),
            )
        )
        for provider in (
            ApplyProvider.LEVER,
            ApplyProvider.ASHBY,
            ApplyProvider.WORKABLE,
            ApplyProvider.SMARTRECRUITERS,
            ApplyProvider.GENERIC,
            ApplyProvider.UNKNOWN,
        ):
            with pytest.raises(AtsUnsupportedError, match="not supported"):
                gateway.inspect(provider, "https://example.com/job/1")
            with pytest.raises(AtsUnsupportedError, match="not supported"):
                gateway.submit(provider, "https://example.com/job/1", answers={}, files={})

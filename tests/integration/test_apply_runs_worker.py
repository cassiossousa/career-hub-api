"""Integration tests: apply worker pipeline against real PostgreSQL."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Connection

from job_tracker_api.domain.apply_runs import (
    ApplyReviewAction,
    ApplyRun,
    ApplyRunStatus,
)
from job_tracker_api.domain.validation import ApplicationId
from job_tracker_api.infrastructure.repositories import (
    SqlAlchemyApplicationRepository,
)
from tests.integration.apply_harness import (
    StubLlm,
    WorkerHarness,
    seed_apply_application,
)
from tests.integration.conftest import QueryCounter
from tests.integration.payloads import RESUME_PAYLOAD

pytestmark = pytest.mark.integration


def _seed_apply_context(
    client: TestClient, auth_headers: dict[str, str], app_id: ApplicationId
) -> None:
    client.put(
        f"/api/applications/{app_id}/resume",
        json=RESUME_PAYLOAD,
        headers=auth_headers,
    )
    client.put(
        "/api/facts/email",
        json={"category": "contact", "value": "ada@example.com"},
        headers=auth_headers,
    )
    client.put(
        "/api/facts/work_authorization",
        json={"category": "work_authorization", "value": "Yes"},
        headers=auth_headers,
    )


def _assert_inspected_answers(inspected: ApplyRun) -> None:
    assert inspected.form_fields
    answers = inspected.proposed_answers
    assert answers["email"].value == "ada@example.com"
    assert answers["auth"].value == "Yes"
    assert answers["resume"].value == "resume.txt"
    assert "essay" not in answers
    # Artifact snapshot stored for the reviewer.
    assert "resume.txt" in inspected.artifacts


class TestApplyWorkerFlow:
    """End-to-end queue drain against real Postgres + scripted ATS."""

    def test_inspect_review_manual_submit_lifecycle(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        db_connection: tuple[Connection, QueryCounter],
    ) -> None:
        app_id = seed_apply_application(
            integration_client,
            auth_headers,
            "https://boards.greenhouse.io/acme/jobs/77",
        )
        _seed_apply_context(integration_client, auth_headers, app_id)

        h = WorkerHarness(db_connection[0])
        run = h.service.enqueue(app_id)
        assert run.status is ApplyRunStatus.QUEUED

        inspected = h.processor.inspect_next()
        assert inspected is not None
        assert inspected.status is ApplyRunStatus.READY_FOR_REVIEW
        assert inspected.attempt == 1
        _assert_inspected_answers(inspected)

        # Round-trip: a fresh read sees the JSONB payloads.
        stored = h.service.get_run(inspected.id)
        assert stored.proposed_answers["email"].value == "ada@example.com"
        artifact = h.service.get_artifact(stored.id, "resume.txt")
        assert artifact["contentType"] == "text/plain"
        assert "Cassio" in artifact["text"]

        approved = h.service.review(stored.id, action=ApplyReviewAction.APPROVE, answers=None)
        assert approved.status is ApplyRunStatus.APPROVED

        # Failsafe: approving parks the run — the worker has no submit
        # step and nothing was posted to the ATS.
        assert h.processor.inspect_next() is None
        parked = h.service.get_run(stored.id)
        assert parked.status is ApplyRunStatus.APPROVED
        still_saved = SqlAlchemyApplicationRepository(h.session).get(app_id)
        assert still_saved is not None
        assert still_saved.status.value == "saved"

        # The human submits on the employer site, then records it.
        marked = h.service.review(stored.id, action=ApplyReviewAction.MARK_SUBMITTED, answers=None)
        assert marked.status is ApplyRunStatus.SUBMITTED
        assert marked.submitted_at is not None
        assert marked.result == {"submittedBy": "manual"}

        # The application advanced out of `saved`.
        application = SqlAlchemyApplicationRepository(h.session).get(app_id)
        assert application is not None
        assert application.status.value == "applied"

        # Queue drained: nothing left to claim.
        assert h.processor.inspect_next() is None

    def test_inspect_unsupported_provider_uses_generic_checklist(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        db_connection: tuple[Connection, QueryCounter],
    ) -> None:
        """Unsupported providers still produce a reviewable packet (ADR 0037)."""
        app_id = seed_apply_application(
            integration_client,
            auth_headers,
            "https://jobs.lever.co/acme/123",
        )

        h = WorkerHarness(db_connection[0])
        h.service.enqueue(app_id)
        run = h.processor.inspect_next()
        assert run is not None
        assert run.provider.value == "lever"
        assert run.status is ApplyRunStatus.READY_FOR_REVIEW
        assert run.error is None
        assert run.result == {"formSource": "generic"}
        assert run.form_fields
        assert "cover_letter.txt" in run.artifacts

    def test_llm_draft_answers_and_token_budget(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        db_connection: tuple[Connection, QueryCounter],
    ) -> None:
        """Free-text fields get AI drafts; usage feeds llm_tokens_since."""
        app_id = seed_apply_application(
            integration_client,
            auth_headers,
            "https://boards.greenhouse.io/acme/jobs/88",
        )
        h = WorkerHarness(db_connection[0], llm=StubLlm(), llm_budget=10_000)

        h.service.enqueue(app_id)
        run = h.processor.inspect_next()
        assert run is not None
        assert run.status is ApplyRunStatus.READY_FOR_REVIEW
        essay = run.proposed_answers["essay"]
        assert essay.value == "Drafted by the stub LLM."
        assert essay.source.value == "ai"
        # Canonical questions are never LLM-answered.
        assert "auth" not in run.proposed_answers

        month_start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        assert h.events.llm_tokens_since(month_start) == 70
        # Events older than the window do not count.
        assert h.events.llm_tokens_since(month_start + timedelta(days=40)) == 0

    def test_redraft_replaces_ai_answers_keeps_manual(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        db_connection: tuple[Connection, QueryCounter],
    ) -> None:
        """Service redraft swaps AI drafts; manual/fact answers survive."""
        app_id = seed_apply_application(
            integration_client,
            auth_headers,
            "https://boards.greenhouse.io/acme/jobs/89",
        )
        h = WorkerHarness(db_connection[0], llm=StubLlm(["First draft", "Second draft"]))

        h.service.enqueue(app_id)
        run = h.processor.inspect_next()
        assert run is not None
        assert run.proposed_answers["essay"].value == "First draft"

        reviewed = h.service.review(
            run.id, action=ApplyReviewAction.EDIT, answers={"email": "me@x.com"}
        )
        redrafted = h.service.redraft(reviewed.id)
        assert redrafted.proposed_answers["essay"].value == "Second draft"
        assert redrafted.proposed_answers["essay"].source.value == "ai"
        assert redrafted.proposed_answers["email"].value == "me@x.com"
        assert redrafted.proposed_answers["email"].source.value == "manual"
        assert redrafted.status is ApplyRunStatus.READY_FOR_REVIEW

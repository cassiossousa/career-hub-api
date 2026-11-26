"""Integration tests: apply worker pipeline against real PostgreSQL."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from job_tracker_api.domain.apply_forms import (
    ApplyFormField,
    ApplyFormFieldKind,
    ApplyProvider,
    AtsFile,
    AtsInspection,
    AtsSubmitResult,
)
from job_tracker_api.domain.apply_runs import (
    ApplyReviewAction,
    ApplyRunStatus,
    AtsUnsupportedError,
)
from job_tracker_api.domain.llm import LlmCompletion
from job_tracker_api.domain.validation import ApplicationId
from job_tracker_api.infrastructure.repositories import (
    SqlAlchemyApplicationEventRepository,
    SqlAlchemyApplicationRepository,
    SqlAlchemyApplyRunRepository,
    SqlAlchemyCoverLetterRepository,
    SqlAlchemyJobRepository,
    SqlAlchemyPortfolioRepository,
    SqlAlchemyProfileFactRepository,
    SqlAlchemyResumeRepository,
)
from job_tracker_api.services.apply_llm import ApplyAnswerDrafter
from job_tracker_api.services.apply_processor import ApplyRunProcessor
from job_tracker_api.services.apply_runs import ApplyRunService
from tests.integration.conftest import QueryCounter
from tests.integration.payloads import (
    PORTFOLIO_PAYLOAD,
    RESUME_PAYLOAD,
    create_job,
)

pytestmark = pytest.mark.integration


def _seeded_application(client: TestClient, headers: dict[str, str], url: str) -> ApplicationId:
    client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=headers)
    job = create_job(client, headers, url=url)
    created = client.post("/api/applications", json={"jobId": job["id"]}, headers=headers)
    assert created.status_code == 201, created.text
    return ApplicationId(created.json()["id"])


class _StubAts:
    """Scripted ATS gateway: canned inspection + successful submit."""

    def __init__(self) -> None:
        self.inspection = AtsInspection(
            fields=(
                ApplyFormField(key="email", label="Email", required=True),
                ApplyFormField(
                    key="auth",
                    label="Are you authorized to work in the US?",
                    required=True,
                ),
                ApplyFormField(
                    key="resume",
                    label="Resume",
                    kind=ApplyFormFieldKind.FILE,
                    required=True,
                ),
                ApplyFormField(key="essay", label="Why do you want to work here?"),
            )
        )
        self.submit_result = AtsSubmitResult(submitted=True, confirmation="greenhouse-ok")
        self.submit_answers: dict[str, str] | None = None
        self.submit_files: dict[str, AtsFile] | None = None

    def inspect(self, provider: ApplyProvider, url: str) -> AtsInspection:
        if provider is not ApplyProvider.GREENHOUSE:
            raise AtsUnsupportedError(f"{provider.value} inspection is not supported")
        return self.inspection

    def submit(
        self,
        provider: ApplyProvider,
        url: str,
        *,
        answers: Mapping[str, str],
        files: Mapping[str, AtsFile],
    ) -> AtsSubmitResult:
        self.submit_answers = dict(answers)
        self.submit_files = dict(files)
        return self.submit_result


class _StubLlm:
    """Deterministic LLM gateway for the worker integration path."""

    def complete(self, *, system: str, user: str, max_tokens: int) -> LlmCompletion:
        return LlmCompletion(
            text='{"answers": {"essay": "Drafted by the stub LLM."}}',
            tokens_in=50,
            tokens_out=20,
            model="stub-llm",
        )


class _WorkerHarness:
    """API service + worker processor sharing one session/transaction."""

    def __init__(
        self,
        connection: Connection,
        *,
        llm: _StubLlm | None = None,
        llm_budget: int = 10_000,
    ) -> None:
        factory = sessionmaker(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        self.session: Session = factory()
        session = self.session
        self.ats = _StubAts()
        runs = SqlAlchemyApplyRunRepository(session)
        applications = SqlAlchemyApplicationRepository(session)
        jobs = SqlAlchemyJobRepository(session)
        events = SqlAlchemyApplicationEventRepository(session)
        self.service = ApplyRunService(runs, applications, jobs, events)
        self.events = events
        drafter = (
            ApplyAnswerDrafter(llm, events, model="stub-llm", monthly_token_budget=llm_budget)
            if llm is not None
            else None
        )
        self.processor = ApplyRunProcessor(
            runs,
            applications,
            jobs,
            SqlAlchemyResumeRepository(session),
            SqlAlchemyCoverLetterRepository(session),
            SqlAlchemyProfileFactRepository(session),
            SqlAlchemyPortfolioRepository(session),
            events,
            self.ats,
            answer_drafter=drafter,
        )


class TestApplyWorkerFlow:
    """End-to-end queue drain against real Postgres + scripted ATS."""

    def test_inspect_review_submit_lifecycle(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        db_connection: tuple[Connection, QueryCounter],
    ) -> None:
        app_id = _seeded_application(
            integration_client,
            auth_headers,
            "https://boards.greenhouse.io/acme/jobs/77",
        )
        integration_client.put(
            f"/api/applications/{app_id}/resume",
            json=RESUME_PAYLOAD,
            headers=auth_headers,
        )
        integration_client.put(
            "/api/facts/email",
            json={"category": "contact", "value": "ada@example.com"},
            headers=auth_headers,
        )
        integration_client.put(
            "/api/facts/work_authorization",
            json={"category": "work_authorization", "value": "Yes"},
            headers=auth_headers,
        )

        h = _WorkerHarness(db_connection[0])
        run = h.service.enqueue(app_id)
        assert run.status is ApplyRunStatus.QUEUED

        inspected = h.processor.inspect_next()
        assert inspected is not None
        assert inspected.status is ApplyRunStatus.READY_FOR_REVIEW
        assert inspected.attempt == 1
        assert inspected.form_fields
        answers = inspected.proposed_answers
        assert answers["email"].value == "ada@example.com"
        assert answers["auth"].value == "Yes"
        assert answers["resume"].value == "resume.txt"
        assert "essay" not in answers
        # Artifact snapshot stored for the reviewer.
        assert "resume.txt" in inspected.artifacts

        # Round-trip: a fresh read sees the JSONB payloads.
        stored = h.service.get_run(inspected.id)
        assert stored.proposed_answers["email"].value == "ada@example.com"
        artifact = h.service.get_artifact(stored.id, "resume.txt")
        assert artifact["contentType"] == "text/plain"
        assert "Cassio" in artifact["text"]

        approved = h.service.review(stored.id, action=ApplyReviewAction.APPROVE, answers=None)
        assert approved.status is ApplyRunStatus.APPROVED

        submitted = h.processor.submit_next()
        assert submitted is not None
        assert submitted.status is ApplyRunStatus.SUBMITTED
        assert submitted.submitted_at is not None
        assert submitted.result == {"confirmation": "greenhouse-ok"}
        assert h.ats.submit_answers is not None
        assert h.ats.submit_answers["email"] == "ada@example.com"
        assert h.ats.submit_files is not None
        assert "resume.txt" in h.ats.submit_files

        # The application advanced out of `saved`.
        application = SqlAlchemyApplicationRepository(h.session).get(app_id)
        assert application is not None
        assert application.status.value == "applied"

        # Queue drained: nothing left to claim.
        assert h.processor.inspect_next() is None
        assert h.processor.submit_next() is None

    def test_inspect_unsupported_provider_parks_needs_human(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        db_connection: tuple[Connection, QueryCounter],
    ) -> None:
        app_id = _seeded_application(
            integration_client,
            auth_headers,
            "https://jobs.lever.co/acme/123",
        )

        h = _WorkerHarness(db_connection[0])
        h.service.enqueue(app_id)
        run = h.processor.inspect_next()
        assert run is not None
        assert run.provider.value == "lever"
        assert run.status is ApplyRunStatus.NEEDS_HUMAN
        assert run.error is not None

    def test_llm_draft_answers_and_token_budget(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        db_connection: tuple[Connection, QueryCounter],
    ) -> None:
        """Free-text fields get AI drafts; usage feeds llm_tokens_since."""
        from datetime import UTC, datetime, timedelta

        app_id = _seeded_application(
            integration_client,
            auth_headers,
            "https://boards.greenhouse.io/acme/jobs/88",
        )
        h = _WorkerHarness(db_connection[0], llm=_StubLlm(), llm_budget=10_000)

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

"""Shared harness for apply-run service tests (fakes + both services)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime

import pytest

import job_tracker_api.services.apply_llm as apply_llm
from job_tracker_api.domain.application_events import (
    ApplicationEventDraft,
    ApplicationEventKind,
)
from job_tracker_api.domain.applications import (
    ApplicationDraft,
    ApplicationStatus,
)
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
    ApplyRun,
    ApplyRunStatus,
)
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.llm import LlmGateway
from job_tracker_api.domain.profile_facts import (
    FactCategory,
    ProfileFactDraft,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    ApplyRunId,
    JobId,
    PortfolioId,
)
from job_tracker_api.services.apply_llm_cover import ApplyCoverLetterDrafter
from job_tracker_api.services.apply_processor import ApplyRunProcessor
from job_tracker_api.services.apply_runs import ApplyRunService
from tests.support.fakes import (
    FakeApplicationEventRepository,
    FakeApplicationRepository,
    FakeApplyRunRepository,
    FakeCoverLetterRepository,
    FakeJobRepository,
    FakePortfolioRepository,
    FakeProfileFactRepository,
    FakeResumeRepository,
    job,
    portfolio,
    resume_content,
)
from tests.support.fakes.builders import NOW
from tests.support.fakes.llm import FakeLlmGateway


class FakeAtsGateway:
    """Scripted ATS gateway: records calls, replays configured outcomes."""

    def __init__(self) -> None:
        self.inspection: AtsInspection | None = None
        self.inspect_error: Exception | None = None
        self.submit_result: AtsSubmitResult | None = None
        self.submit_error: Exception | None = None
        self.inspect_calls: list[tuple[ApplyProvider, str]] = []
        self.submit_calls: list[tuple[ApplyProvider, str, dict[str, str], dict[str, AtsFile]]] = []

    def inspect(self, provider: ApplyProvider, url: str) -> AtsInspection:
        self.inspect_calls.append((provider, url))
        if self.inspect_error is not None:
            raise self.inspect_error
        assert self.inspection is not None
        return self.inspection

    def submit(
        self,
        provider: ApplyProvider,
        url: str,
        *,
        answers: Mapping[str, str],
        files: Mapping[str, AtsFile],
    ) -> AtsSubmitResult:
        self.submit_calls.append((provider, url, dict(answers), dict(files)))
        if self.submit_error is not None:
            raise self.submit_error
        assert self.submit_result is not None
        return self.submit_result


def _greenhouse_job() -> Job:
    return replace(job(7), url="https://boards.greenhouse.io/acme/jobs/42")


def make_inspection() -> AtsInspection:
    return AtsInspection(
        fields=(
            ApplyFormField(key="email", label="Email", required=True),
            ApplyFormField(
                key="auth",
                label="Are you authorized to work in the US?",
                kind=ApplyFormFieldKind.TEXT,
                required=True,
            ),
            ApplyFormField(key="essay", label="Why do you want to work here?"),
        )
    )


class ApplyHarness:
    """In-memory fakes wired into the API service and the worker processor."""

    def __init__(self) -> None:
        self.ats = FakeAtsGateway()
        self.jobs = FakeJobRepository([_greenhouse_job()])
        self.apps = FakeApplicationRepository()
        self.runs = FakeApplyRunRepository()
        self.resumes = FakeResumeRepository()
        self.letters = FakeCoverLetterRepository()
        self.facts = FakeProfileFactRepository()
        self.portfolio = FakePortfolioRepository(portfolio())
        self.events = FakeApplicationEventRepository()
        self.service = ApplyRunService(self.runs, self.apps, self.jobs, self.events)
        self.processor = ApplyRunProcessor(
            self.runs,
            self.apps,
            self.jobs,
            self.resumes,
            self.letters,
            self.facts,
            self.portfolio,
            self.events,
            self.ats,
        )

    def attach_drafter(self, llm: LlmGateway) -> None:
        """Rebuild the processor with an LLM answer drafter attached."""
        self.processor = ApplyRunProcessor(
            self.runs,
            self.apps,
            self.jobs,
            self.resumes,
            self.letters,
            self.facts,
            self.portfolio,
            self.events,
            self.ats,
            answer_drafter=ApplyCoverLetterDrafter(
                llm, self.events, model="fake-model", monthly_token_budget=10_000
            ),
        )

    def attach_redraft_drafter(self, llm: LlmGateway) -> None:
        """Rebuild the API service with facts + an LLM drafter for redraft."""
        self.service = ApplyRunService(
            self.runs,
            self.apps,
            self.jobs,
            self.events,
            facts=self.facts,
            answer_drafter=ApplyCoverLetterDrafter(
                llm, self.events, model="fake-model", monthly_token_budget=10_000
            ),
        )

    def application(self, status: ApplicationStatus = ApplicationStatus.SAVED) -> ApplicationId:
        app = self.apps.add(ApplicationDraft(job_id=JobId(7), status=status), PortfolioId(1))
        return app.id

    def seed_facts(self) -> None:
        self.facts.upsert(
            ProfileFactDraft(key="email", category=FactCategory.CONTACT, value="ada@example.com")
        )
        self.facts.upsert(
            ProfileFactDraft(
                key="work_authorization",
                category=FactCategory.WORK_AUTHORIZATION,
                value="Yes",
            )
        )

    def inspected(self) -> ApplyRun:
        """Enqueue + inspect; returns the run now at ready_for_review."""
        self.ats.inspection = make_inspection()
        app_id = self.application()
        self.service.enqueue(app_id)
        run = self.processor.inspect_next()
        assert run is not None
        assert run.status is ApplyRunStatus.READY_FOR_REVIEW
        return run

    def approved(self) -> tuple[ApplyRun, ApplicationId]:
        """Full path to an approved run with a resume attached."""
        self.seed_facts()
        app_id = self.application()
        self.resumes.upsert_for_application(app_id, resume_content(), submitted=False)
        self.ats.inspection = make_inspection()
        self.ats.submit_result = AtsSubmitResult(submitted=True, confirmation="ok")
        self.service.enqueue(app_id)
        self.processor.inspect_next()
        run = self.runs.runs[-1]
        self.service.review(
            run.id,
            action=ApplyReviewAction.EDIT,
            answers={"email": "me@x.com", "auth": "Yes"},
        )
        approved = self.service.review(run.id, action=ApplyReviewAction.APPROVE, answers=None)
        return approved, app_id


@pytest.fixture
def harness() -> ApplyHarness:
    return ApplyHarness()


@pytest.fixture
def inspection() -> AtsInspection:
    return make_inspection()


@pytest.fixture
def llm_run() -> ApplyRun:
    return ApplyRun(
        id=ApplyRunId(1),
        application_id=ApplicationId(9),
        job_id=JobId(7),
        status=ApplyRunStatus.INSPECTING,
        provider=ApplyProvider.GREENHOUSE,
        created_at=NOW,
        updated_at=NOW,
    )


@pytest.fixture
def fake_llm() -> FakeLlmGateway:
    return FakeLlmGateway()


@pytest.fixture
def llm_events() -> FakeApplicationEventRepository:
    return FakeApplicationEventRepository()


@pytest.fixture
def llm_drafter(
    fake_llm: FakeLlmGateway, llm_events: FakeApplicationEventRepository
) -> ApplyCoverLetterDrafter:
    return ApplyCoverLetterDrafter(
        fake_llm, llm_events, model="fake-model", monthly_token_budget=10_000
    )


@pytest.fixture
def exhausted_llm_events(
    monkeypatch: pytest.MonkeyPatch, llm_events: FakeApplicationEventRepository
) -> FakeApplicationEventRepository:
    """Events repo with the monthly LLM token budget already spent."""
    monkeypatch.setattr(apply_llm, "_month_start", lambda: datetime(2025, 1, 1, tzinfo=UTC))
    llm_events.add(
        ApplicationEventDraft(
            application_id=ApplicationId(1),
            kind=ApplicationEventKind.APPLY_LLM_DRAFT,
            payload={"tokens_in": 20_000, "tokens_out": 0},
        )
    )
    return llm_events

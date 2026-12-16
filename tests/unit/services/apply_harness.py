"""In-memory apply-run harness: fakes wired into the API service and worker."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.applications import (
    ApplicationDraft,
    ApplicationStatus,
)
from job_tracker_api.domain.apply_forms import (
    ApplyFormField,
    ApplyFormFieldKind,
    ApplyProvider,
    AtsInspection,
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
    JobId,
    PortfolioId,
)
from job_tracker_api.services.apply_llm_cover import ApplyCoverLetterDrafter
from job_tracker_api.services.apply_politeness import ApplyInspectLimiter
from job_tracker_api.services.apply_processor import (
    ApplyRunProcessor,
    ApplyRunProcessorDeps,
)
from job_tracker_api.services.apply_runs import ApplyRunService, ApplyRunServiceDeps
from job_tracker_api.services.salary_benchmark import SalaryBenchmarkService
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


class FakeAtsGateway:
    """Scripted ATS gateway: records inspect calls, replays outcomes.

    There is deliberately no ``submit`` — the domain protocol is
    inspect-only (ADR 0032).
    """

    def __init__(self) -> None:
        self.inspection: AtsInspection | None = None
        self.inspect_error: Exception | None = None
        self.inspect_calls: list[tuple[ApplyProvider, str]] = []

    def inspect(self, provider: ApplyProvider, url: str) -> AtsInspection:
        self.inspect_calls.append((provider, url))
        if self.inspect_error is not None:
            raise self.inspect_error
        assert self.inspection is not None
        return self.inspection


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
        self.salary = SalaryBenchmarkService(self.jobs, self.apps)
        self.service = ApplyRunService(
            ApplyRunServiceDeps(
                runs=self.runs,
                applications=self.apps,
                jobs=self.jobs,
                resumes=self.resumes,
                events=self.events,
            )
        )
        self.processor = self._make_processor()

    def _make_processor(
        self,
        *,
        answer_drafter: ApplyCoverLetterDrafter | None = None,
        inspect_limiter: ApplyInspectLimiter | None = None,
    ) -> ApplyRunProcessor:
        return ApplyRunProcessor(
            ApplyRunProcessorDeps(
                runs=self.runs,
                jobs=self.jobs,
                resumes=self.resumes,
                cover_letters=self.letters,
                facts=self.facts,
                portfolio=self.portfolio,
                events=self.events,
                ats=self.ats,
                salary=self.salary,
            ),
            answer_drafter=answer_drafter,
            inspect_limiter=inspect_limiter,
        )

    def attach_drafter(self, llm: LlmGateway) -> None:
        """Rebuild the processor with an LLM answer drafter attached."""
        self.processor = self._make_processor(
            answer_drafter=ApplyCoverLetterDrafter(
                llm, self.events, model="fake-model", monthly_token_budget=10_000
            )
        )

    def attach_limiter(self, limiter: ApplyInspectLimiter) -> None:
        """Rebuild the processor with an inspection budget attached."""
        self.processor = self._make_processor(inspect_limiter=limiter)

    def attach_redraft_drafter(self, llm: LlmGateway) -> None:
        """Rebuild the API service with facts + an LLM drafter for redraft."""
        self.service = ApplyRunService(
            ApplyRunServiceDeps(
                runs=self.runs,
                applications=self.apps,
                jobs=self.jobs,
                resumes=self.resumes,
                events=self.events,
                facts=self.facts,
                answer_drafter=ApplyCoverLetterDrafter(
                    llm, self.events, model="fake-model", monthly_token_budget=10_000
                ),
            )
        )

    def application(
        self,
        status: ApplicationStatus = ApplicationStatus.SAVED,
        *,
        job_id: JobId | None = None,
    ) -> ApplicationId:
        app = self.apps.add(
            ApplicationDraft(job_id=job_id or JobId(7), status=status), PortfolioId(1)
        )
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

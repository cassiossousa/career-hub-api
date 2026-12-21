"""ResumeTailoringService: suggestions + dry-run LLM drafts (never persisted)."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from job_tracker_api.domain.application_events import ApplicationEventKind
from job_tracker_api.domain.applications import (
    ApplicationDraft,
    ApplicationNotFoundError,
    ApplicationPatch,
    ApplicationStatus,
)
from job_tracker_api.domain.content_tokens import (
    DEV_YEARS_PLACEHOLDER,
    years_of_experience,
)
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.resumes import ResumeLockedError, ResumeNotFoundError
from job_tracker_api.domain.validation import (
    ApplicationId,
    DomainValidationError,
    JobId,
    PortfolioId,
)
from job_tracker_api.services.matching import MatchService
from job_tracker_api.services.resume_tailoring import (
    ResumeTailoringDeps,
    ResumeTailoringService,
)
from job_tracker_api.services.resume_tailoring_llm import ResumeTailoringDrafter
from tests.support.fakes import (
    FakeApplicationEventRepository,
    FakeApplicationRepository,
    FakeJobRepository,
    FakePortfolioRepository,
    FakeResumeRepository,
    job,
    portfolio,
    resume_content,
)
from tests.support.fakes.llm import FakeLlmGateway


def _tailoring_job() -> Job:
    return replace(
        job(7),
        source=JobSource.GREENHOUSE,
        title="Senior Backend Engineer",
        description="Kubernetes and Go required.",
        remote=True,
    )


class _Harness:
    def __init__(self, *, with_resume: bool = True) -> None:
        self.jobs = FakeJobRepository([_tailoring_job()])
        self.portfolio = FakePortfolioRepository(portfolio())
        self.resumes = FakeResumeRepository()
        self.apps = FakeApplicationRepository()
        self.events = FakeApplicationEventRepository()
        self.match = MatchService(self.jobs, self.portfolio, self.resumes, self.apps)
        self.app_id = self.apps.add(
            ApplicationDraft(job_id=JobId(7), status=ApplicationStatus.SAVED),
            PortfolioId(1),
        ).id
        if with_resume:
            self.resumes.upsert_for_application(self.app_id, resume_content(), submitted=False)

    def service(self, drafter: ResumeTailoringDrafter | None = None) -> ResumeTailoringService:
        return ResumeTailoringService(
            ResumeTailoringDeps(
                match=self.match,
                resumes=self.resumes,
                applications=self.apps,
                jobs=self.jobs,
                events=self.events,
                drafter=drafter,
            )
        )


def _drafter(events: FakeApplicationEventRepository, llm: FakeLlmGateway) -> ResumeTailoringDrafter:
    return ResumeTailoringDrafter(llm, events, model="fake-model", monthly_token_budget=10_000)


class TestSuggestions:
    def test_returns_deterministic_suggestions(self) -> None:
        harness = _Harness()
        suggestions = harness.service().suggestions(harness.app_id)
        assert isinstance(suggestions.missing_terms, tuple)
        assert suggestions.guidance

    def test_unknown_application_404s(self) -> None:
        harness = _Harness()
        with pytest.raises(ApplicationNotFoundError):
            harness.service().suggestions(ApplicationId(999))


class TestTailor:
    def test_disabled_llm_raises_validation_error(self) -> None:
        harness = _Harness()
        with pytest.raises(DomainValidationError, match="disabled"):
            harness.service().tailor(harness.app_id)

    def test_missing_resume_404s(self) -> None:
        harness = _Harness(with_resume=False)
        llm = FakeLlmGateway()
        service = harness.service(_drafter(harness.events, llm))
        with pytest.raises(ResumeNotFoundError):
            service.tailor(harness.app_id)

    def test_submitted_application_is_locked(self) -> None:
        harness = _Harness()
        harness.apps.update(
            harness.app_id,
            ApplicationPatch(status=ApplicationStatus.APPLIED),
        )
        llm = FakeLlmGateway()
        service = harness.service(_drafter(harness.events, llm))
        with pytest.raises(ResumeLockedError):
            service.tailor(harness.app_id)

    def test_draft_returns_document_and_never_persists(self) -> None:
        harness = _Harness()
        base = resume_content()
        llm = FakeLlmGateway(text=json.dumps({"document": base.to_dict()}))
        service = harness.service(_drafter(harness.events, llm))
        draft = service.tailor(harness.app_id)
        assert draft.document.locale == base.locale
        assert draft.guard["passed"] is True
        stored = harness.resumes.get_by_application(harness.app_id)
        assert stored is not None
        assert stored.content == base  # dry run: nothing written
        kinds = [e.kind for e in harness.events.events]
        assert ApplicationEventKind.RESUME_TAILORING in kinds

    def test_guard_violations_reported_not_raised(self) -> None:
        harness = _Harness()
        tampered = resume_content().to_dict()
        tampered["locale"] = "pt-BR"
        llm = FakeLlmGateway(text=json.dumps({"document": tampered}))
        service = harness.service(_drafter(harness.events, llm))
        draft = service.tailor(harness.app_id)
        assert draft.guard["passed"] is False
        violations = draft.guard["violations"]
        assert isinstance(violations, list)
        assert "locale_changed" in violations

    def test_drafter_prompt_sees_resolved_dev_years(self) -> None:
        harness = _Harness()
        token_base = replace(
            resume_content(), summary=f"Engineer with {DEV_YEARS_PLACEHOLDER}+ years"
        )
        harness.resumes.upsert_for_application(harness.app_id, token_base, submitted=False)
        llm = FakeLlmGateway(text=json.dumps({"document": token_base.to_dict()}))
        service = harness.service(_drafter(harness.events, llm))

        service.tailor(harness.app_id)

        expected = str(years_of_experience(datetime.now(UTC).date()))
        prompt = str(llm.calls[0]["user"])
        assert f"Engineer with {expected}+ years" in prompt
        assert DEV_YEARS_PLACEHOLDER not in prompt
        stored = harness.resumes.get_by_application(harness.app_id)
        assert stored is not None
        assert stored.content.summary == token_base.summary

    def test_llm_failure_surfaces_as_validation_error(self) -> None:
        harness = _Harness()
        llm = FakeLlmGateway(text="not json at all")
        service = harness.service(_drafter(harness.events, llm))
        with pytest.raises(DomainValidationError, match="tailoring failed"):
            service.tailor(harness.app_id)

    def test_zero_budget_never_calls_llm(self) -> None:
        harness = _Harness()
        llm = FakeLlmGateway()
        drafter = ResumeTailoringDrafter(llm, harness.events, model="m", monthly_token_budget=0)
        service = harness.service(drafter)
        with pytest.raises(DomainValidationError, match="tailoring failed"):
            service.tailor(harness.app_id)
        assert llm.calls == []

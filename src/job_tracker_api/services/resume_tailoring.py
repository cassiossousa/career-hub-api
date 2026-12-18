"""Resume tailoring service: deterministic suggestions + dry-run LLM drafts.

``suggestions`` always works — it derives honest guidance from the runtime
match score. ``tailor`` is a *dry run*: it asks the optional LLM drafter for
a rewritten ``ResumeContent``, runs the fabrication guards, and returns the
result for preview. Nothing is persisted here — the human reviews the draft
and saves it through the existing ``PUT /resume`` path, which keeps the
lock-on-submit rule and makes every accepted document schema-versioned.
See ``.agents/context/0035-resume-document-schema.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from job_tracker_api.domain.application_events import (
    ApplicationEventDraft,
    ApplicationEventKind,
    ApplicationEventRepository,
)
from job_tracker_api.domain.application_jobs import resolve_application_job
from job_tracker_api.domain.applications import (
    ApplicationRepository,
    ApplicationStatus,
)
from job_tracker_api.domain.content_tokens import resolve_content_tokens
from job_tracker_api.domain.jobs import JobRepository
from job_tracker_api.domain.resume_tailoring import (
    TailoringSuggestions,
    guard_report,
    suggest_tailoring,
    validate_tailored_resume,
)
from job_tracker_api.domain.resumes import (
    ResumeContent,
    ResumeLockedError,
    ResumeNotFoundError,
    ResumeRepository,
)
from job_tracker_api.domain.validation import ApplicationId, DomainValidationError
from job_tracker_api.services.matching import MatchService
from job_tracker_api.services.resume_tailoring_llm import ResumeTailoringDrafter


@dataclass(frozen=True, slots=True)
class TailoredResumeDraft:
    """A previewable LLM rewrite plus its audit context — never persisted."""

    document: ResumeContent
    suggestions: TailoringSuggestions
    guard: Mapping[str, object]
    meta: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class ResumeTailoringDeps:
    """Services wired into ``ResumeTailoringService``."""

    match: MatchService
    resumes: ResumeRepository
    applications: ApplicationRepository
    jobs: JobRepository
    events: ApplicationEventRepository
    drafter: ResumeTailoringDrafter | None = None


class ResumeTailoringService:
    """Suggestions and dry-run tailoring for one application's resume."""

    def __init__(self, deps: ResumeTailoringDeps) -> None:
        self._match = deps.match
        self._resumes = deps.resumes
        self._applications = deps.applications
        self._jobs = deps.jobs
        self._events = deps.events
        self._drafter = deps.drafter

    @property
    def llm_enabled(self) -> bool:
        return self._drafter is not None

    def suggestions(self, application_id: ApplicationId) -> TailoringSuggestions:
        application, job = resolve_application_job(self._applications, self._jobs, application_id)
        match = self._match.match_application(application.id)
        return suggest_tailoring(job, match)

    def tailor(self, application_id: ApplicationId) -> TailoredResumeDraft:
        """Dry-run LLM rewrite; raises when tailoring is unavailable."""
        application, job = resolve_application_job(self._applications, self._jobs, application_id)
        if application.status is not ApplicationStatus.SAVED:
            raise ResumeLockedError(
                f"resume for application {application_id} was already submitted"
            )
        resume = self._resumes.get_by_application(application_id)
        if resume is None:
            raise ResumeNotFoundError(f"application {application_id} has no resume")
        if self._drafter is None:
            raise DomainValidationError("LLM resume tailoring is disabled")
        match = self._match.match_application(application.id)
        suggestions = suggest_tailoring(job, match)
        # The drafter sees resolved text (``{{dev_years}}`` -> number); the
        # stored base keeps the token so unsaved content stays self-updating.
        drafted = self._drafter.draft(
            application_id=application.id,
            job=job,
            base=resolve_content_tokens(resume.content, today=datetime.now(UTC).date()),
            suggestions=suggestions,
        )
        if drafted is None:
            raise DomainValidationError(
                "resume tailoring failed; see the application event timeline"
            )
        document, meta = drafted
        violations = validate_tailored_resume(resume.content, document)
        report = guard_report(violations)
        self._events.add(
            ApplicationEventDraft(
                application_id=application.id,
                kind=ApplicationEventKind.RESUME_TAILORING,
                payload={
                    "target": "resume",
                    "outcome": "guard_failed" if violations else "guard_passed",
                    "violations": list(violations),
                },
            )
        )
        return TailoredResumeDraft(
            document=document,
            suggestions=suggestions,
            guard=report,
            meta=meta,
        )

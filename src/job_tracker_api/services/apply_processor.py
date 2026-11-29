"""Apply-run processor: worker-facing inspect pipeline step.

Claims ``queued`` runs (inspect -> ``ready_for_review``). Approved runs
are never claimed — submission is a manual human action on the employer
site, recorded via the ``mark_submitted`` review action. The API never
calls this — ``apply_worker.py`` drains the queue through this class.
See ``.agents/context/0029-apply-runs.md`` and ``.agents/context/0032-manual-submit.md``.
"""

from __future__ import annotations

from collections.abc import Sequence

from job_tracker_api.domain.application_events import (
    ApplicationEventDraft,
    ApplicationEventKind,
    ApplicationEventRepository,
)
from job_tracker_api.domain.apply_answers import (
    TEMPLATE_ANSWER_CONFIDENCE,
    is_cover_letter_upload,
    propose_cover_letter_uploads,
    resolve_answers,
)
from job_tracker_api.domain.apply_artifacts import (
    COVER_LETTER_FILENAME,
    RESUME_CONTENT_TYPE,
    cover_letter_template,
    submission_files,
)
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    AtsGateway,
    AtsInspection,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_generic_form import generic_inspection
from job_tracker_api.domain.apply_runs import (
    APPLY_RUN_ERROR_MAX_LENGTH,
    ApplyRun,
    ApplyRunPatch,
    ApplyRunRepository,
    ApplyRunStatus,
    AtsUnsupportedError,
)
from job_tracker_api.domain.cover_letters import CoverLetter, CoverLetterRepository
from job_tracker_api.domain.jobs import Job, JobRepository
from job_tracker_api.domain.portfolio import PortfolioRepository
from job_tracker_api.domain.portfolio_content import PortfolioBasics
from job_tracker_api.domain.profile_facts import ProfileFactRepository
from job_tracker_api.domain.resumes import ResumeContent, ResumeRepository
from job_tracker_api.domain.validation import (
    MAX_PAGE_SIZE,
    JobNotFoundError,
)
from job_tracker_api.services.apply_llm_cover import ApplyCoverLetterDrafter
from job_tracker_api.services.apply_politeness import (
    ApplyInspectDeferred,
    ApplyInspectLimiter,
)


class PortfolioBasicsRequiredError(RuntimeError):
    """Raised when no resume/portfolio basics exist to resolve answers."""


class ApplyRunProcessor:
    """Drives claimed runs through inspect; never submits to the ATS."""

    def __init__(
        self,
        runs: ApplyRunRepository,
        jobs: JobRepository,
        resumes: ResumeRepository,
        cover_letters: CoverLetterRepository,
        facts: ProfileFactRepository,
        portfolio: PortfolioRepository,
        events: ApplicationEventRepository,
        ats: AtsGateway,
        *,
        answer_drafter: ApplyCoverLetterDrafter | None = None,
        inspect_limiter: ApplyInspectLimiter | None = None,
    ) -> None:
        self._runs = runs
        self._jobs = jobs
        self._resumes = resumes
        self._cover_letters = cover_letters
        self._facts = facts
        self._portfolio = portfolio
        self._events = events
        self._ats = ats
        self._answer_drafter = answer_drafter
        self._inspect_limiter = inspect_limiter

    def inspect_next(self) -> ApplyRun | None:
        """Worker step: claim a queued run, inspect its form, propose answers."""
        run = self._runs.claim_queued()
        if run is None:
            return None
        try:
            inspection, used_generic = self._inspect_run(run)
        except ApplyInspectDeferred:
            self._defer(run)
            return None
        except Exception as exc:  # worker must record, not die mid-claim
            return self._fail(run, ApplyRunStatus.FAILED, str(exc))
        answers, artifacts = self._propose(run, inspection)
        updated = self._runs.update(
            run.id,
            ApplyRunPatch(
                status=ApplyRunStatus.READY_FOR_REVIEW,
                form_fields=inspection.fields,
                proposed_answers=answers,
                artifacts=artifacts,
                result={"formSource": "generic"} if used_generic else None,
                clear_error=True,
            ),
        )
        return updated if updated is not None else run

    def _inspect_run(self, run: ApplyRun) -> tuple[AtsInspection, bool]:
        """Inspect the employer form; fall back to the generic checklist.

        Unsupported providers and empty inspections still produce a
        reviewable packet — the human fills the real form by hand either
        way (ADR 0032/0037). ``AtsFetchError`` propagates to ``FAILED``.
        """
        job = self._jobs.get(run.job_id)
        if job is None:
            raise JobNotFoundError(f"job {run.job_id} not found")
        if self._inspect_limiter is not None and not self._inspect_limiter.try_acquire(job.url):
            raise ApplyInspectDeferred(f"daily inspection budget exhausted for {job.url}")
        try:
            inspection = self._ats.inspect(run.provider, job.url)
        except AtsUnsupportedError:
            return generic_inspection(), True
        if not inspection.fields:
            return generic_inspection(), True
        return inspection, False

    def _defer(self, run: ApplyRun) -> None:
        """Return a claimed run to ``queued`` when the budget is exhausted."""
        self._runs.update(run.id, ApplyRunPatch(status=ApplyRunStatus.QUEUED, clear_error=True))

    def _propose(
        self, run: ApplyRun, inspection: AtsInspection
    ) -> tuple[dict[str, ProposedAnswer], dict[str, dict[str, str]]]:
        facts, _total = self._facts.list_all(category=None, limit=MAX_PAGE_SIZE, offset=0)
        resume = self._resumes.get_by_application(run.application_id)
        cover_letter = self._cover_letters.get_by_application(run.application_id)
        basics = self._basics(resume_basics=resume.content.basics if resume else None)
        answers = resolve_answers(
            inspection.fields,
            facts=facts,
            basics=basics,
            has_resume=resume is not None,
            has_cover_letter=cover_letter is not None,
        )
        artifacts = self._artifact_previews(resume.content if resume else None, cover_letter)
        job = self._jobs.get(run.job_id)
        letter = None
        if job is not None:
            if self._answer_drafter is not None:
                answers = self._answer_drafter.draft(
                    run=run,
                    job=job,
                    fields=inspection.fields,
                    answers=answers,
                    facts=facts,
                )
                letter = self._answer_drafter.maybe_draft_cover_letter(
                    run=run,
                    job=job,
                    fields=inspection.fields,
                    answers=answers,
                    facts=facts,
                    has_cover_letter=cover_letter is not None,
                    resume=resume.content if resume else None,
                )
            if letter is None and cover_letter is None:
                letter = self._template_cover_letter(
                    job=job,
                    fields=inspection.fields,
                    answers=answers,
                    resume_content=resume.content if resume else None,
                    basics=basics,
                )
        if letter is not None:
            artifacts[COVER_LETTER_FILENAME] = {
                "contentType": RESUME_CONTENT_TYPE,
                "text": letter,
            }
        return answers, artifacts

    @staticmethod
    def _template_cover_letter(
        *,
        job: Job,
        fields: Sequence[ApplyFormField],
        answers: dict[str, ProposedAnswer],
        resume_content: ResumeContent | None,
        basics: PortfolioBasics,
    ) -> str | None:
        """Deterministic letter when the form asks for one and no LLM draft exists."""
        if not any(is_cover_letter_upload(field) and field.key not in answers for field in fields):
            return None
        letter = cover_letter_template(job=job, resume=resume_content, basics=basics)
        propose_cover_letter_uploads(
            fields,
            answers,
            source=ApplyAnswerSource.TEMPLATE,
            confidence=TEMPLATE_ANSWER_CONFIDENCE,
        )
        return letter

    @staticmethod
    def _artifact_previews(
        resume: ResumeContent | None, cover_letter: CoverLetter | None
    ) -> dict[str, dict[str, str]]:
        """Snapshot the attachment previews the reviewer approves."""
        return {
            name: {"contentType": RESUME_CONTENT_TYPE, "text": data.decode("utf-8")}
            for name, data in submission_files(resume=resume, cover_letter=cover_letter).items()
        }

    def _basics(self, *, resume_basics: PortfolioBasics | None) -> PortfolioBasics:
        if resume_basics is not None:
            return resume_basics
        portfolio = self._portfolio.get()
        if portfolio is None or not portfolio.documents:
            raise PortfolioBasicsRequiredError("portfolio document required for auto-apply")
        return next(iter(portfolio.documents.values())).basics

    def _fail(self, run: ApplyRun, status: ApplyRunStatus, message: str) -> ApplyRun:
        error = message[:APPLY_RUN_ERROR_MAX_LENGTH]
        updated = self._runs.update(run.id, ApplyRunPatch(status=status, error=error))
        if updated is not None and status is ApplyRunStatus.FAILED:
            self._events.add(
                ApplicationEventDraft(
                    application_id=run.application_id,
                    kind=ApplicationEventKind.APPLY_FAILED,
                    payload={"run_id": run.id, "error": error},
                )
            )
        return updated if updated is not None else run

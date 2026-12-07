"""Apply-run processor: worker-facing inspect pipeline step.

Claims ``queued`` runs (inspect -> ``ready_for_review``). Approved runs
are never claimed — submission is a manual human action on the employer
site, recorded via the ``mark_submitted`` review action. The API never
calls this — ``apply_worker.py`` drains the queue through this class.
See ``.agents/context/0029-apply-runs.md`` and ``.agents/context/0032-manual-submit.md``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from job_tracker_api.domain.application_events import (
    ApplicationEventDraft,
    ApplicationEventKind,
    ApplicationEventRepository,
)
from job_tracker_api.domain.apply_answers import AnswerContext, resolve_answers
from job_tracker_api.domain.apply_artifacts import (
    COVER_LETTER_FILENAME,
    RESUME_CONTENT_TYPE,
)
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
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
from job_tracker_api.domain.cover_letters import CoverLetterRepository
from job_tracker_api.domain.jobs import JobRepository
from job_tracker_api.domain.portfolio import PortfolioRepository
from job_tracker_api.domain.portfolio_content import PortfolioBasics
from job_tracker_api.domain.profile_facts import ProfileFact, ProfileFactRepository
from job_tracker_api.domain.resumes import ResumeRepository
from job_tracker_api.domain.validation import (
    MAX_PAGE_SIZE,
    JobNotFoundError,
)
from job_tracker_api.services.apply_basics import (
    portfolio_basics,
)
from job_tracker_api.services.apply_llm import AnswerDraftRequest
from job_tracker_api.services.apply_llm_cover import ApplyCoverLetterDrafter
from job_tracker_api.services.apply_politeness import (
    ApplyInspectDeferred,
    ApplyInspectLimiter,
)
from job_tracker_api.services.apply_proposals import (
    ProposalInputs,
    artifact_previews,
    template_letter,
)
from job_tracker_api.services.salary_benchmark import SalaryBenchmarkService


@dataclass(frozen=True)
class ApplyRunProcessorDeps:
    """Repositories + ATS gateway wired into ``ApplyRunProcessor``."""

    runs: ApplyRunRepository
    jobs: JobRepository
    resumes: ResumeRepository
    cover_letters: CoverLetterRepository
    facts: ProfileFactRepository
    portfolio: PortfolioRepository
    events: ApplicationEventRepository
    ats: AtsGateway
    salary: SalaryBenchmarkService


class ApplyRunProcessor:
    """Drives claimed runs through inspect; never submits to the ATS."""

    def __init__(
        self,
        deps: ApplyRunProcessorDeps,
        *,
        answer_drafter: ApplyCoverLetterDrafter | None = None,
        inspect_limiter: ApplyInspectLimiter | None = None,
    ) -> None:
        self._runs = deps.runs
        self._jobs = deps.jobs
        self._resumes = deps.resumes
        self._cover_letters = deps.cover_letters
        self._facts = deps.facts
        self._portfolio = deps.portfolio
        self._events = deps.events
        self._ats = deps.ats
        self._salary = deps.salary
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

    def _docs(self, run: ApplyRun) -> ProposalInputs:
        facts, _total = self._facts.list_all(category=None, limit=MAX_PAGE_SIZE, offset=0)
        resume = self._resumes.get_by_application(run.application_id)
        cover_letter = self._cover_letters.get_by_application(run.application_id)
        basics = self._basics(resume_basics=resume.content.basics if resume else None)
        return ProposalInputs(facts=facts, resume=resume, cover_letter=cover_letter, basics=basics)

    def _letter(
        self,
        run: ApplyRun,
        inspection: AtsInspection,
        answers: dict[str, ProposedAnswer],
        docs: ProposalInputs,
    ) -> tuple[dict[str, ProposedAnswer], str | None]:
        job = self._jobs.get(run.job_id)
        if job is None:
            return answers, None
        request = AnswerDraftRequest(
            run=run, job=job, fields=inspection.fields, answers=answers, facts=docs.facts
        )
        letter = None
        if self._answer_drafter is not None:
            answers = self._answer_drafter.draft(request)
            request = replace(request, answers=answers)
            letter = self._answer_drafter.maybe_draft_cover_letter(
                request,
                has_cover_letter=docs.cover_letter is not None,
                resume=docs.resume.content if docs.resume else None,
            )
        if letter is None and docs.cover_letter is None:
            letter = template_letter(job, inspection.fields, answers, docs)
        return answers, letter

    def _propose(
        self, run: ApplyRun, inspection: AtsInspection
    ) -> tuple[dict[str, ProposedAnswer], dict[str, dict[str, str]]]:
        docs = self._docs(run)
        answers = resolve_answers(
            inspection.fields,
            context=AnswerContext(
                facts=docs.facts,
                basics=docs.basics,
                has_resume=docs.resume is not None,
                has_cover_letter=docs.cover_letter is not None,
                salary_expectation=self._salary_answer(run, docs.facts),
            ),
        )
        artifacts = artifact_previews(
            docs.resume.content if docs.resume else None, docs.cover_letter
        )
        answers, letter = self._letter(run, inspection, answers, docs)
        if letter is not None:
            artifacts[COVER_LETTER_FILENAME] = {
                "contentType": RESUME_CONTENT_TYPE,
                "text": letter,
            }
        return answers, artifacts

    def _salary_answer(self, run: ApplyRun, facts: Sequence[ProfileFact]) -> ProposedAnswer | None:
        """Salary expectation proposal: fact > job range > market benchmark."""
        job = self._jobs.get(run.job_id)
        if job is None:
            return None
        resolution = self._salary.resolve_salary_expectation(job=job, facts=facts)
        if not resolution.value:
            return None
        source = {
            "fact": ApplyAnswerSource.FACT,
            "job": ApplyAnswerSource.JOB,
        }.get(resolution.source, ApplyAnswerSource.AI)
        return ProposedAnswer(resolution.value, source, resolution.confidence)

    def _basics(self, *, resume_basics: PortfolioBasics | None) -> PortfolioBasics:
        if resume_basics is not None:
            return resume_basics
        return portfolio_basics(self._portfolio)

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

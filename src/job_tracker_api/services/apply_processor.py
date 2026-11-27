"""Apply-run processor: worker-facing inspect/submit pipeline steps.

Claims ``queued`` runs (inspect -> ``ready_for_review``) and ``approved``
runs (submit -> ``submitted``/``failed``/``needs_human``). The API never
calls these — ``apply_worker.py`` drains the queue through this class.
See ``docs/adr/0029-apply-runs.md``.
"""

from __future__ import annotations

from datetime import UTC, datetime

from job_tracker_api.domain.application_events import (
    ApplicationEventDraft,
    ApplicationEventKind,
    ApplicationEventRepository,
)
from job_tracker_api.domain.applications import (
    ApplicationPatch,
    ApplicationRepository,
    ApplicationStatus,
)
from job_tracker_api.domain.apply_answers import resolve_answers
from job_tracker_api.domain.apply_artifacts import (
    COVER_LETTER_FILENAME,
    RESUME_CONTENT_TYPE,
    submission_files,
)
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormFieldKind,
    AtsFile,
    AtsGateway,
    AtsInspection,
    AtsSubmitResult,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import (
    APPLY_RUN_ERROR_MAX_LENGTH,
    ApplyRun,
    ApplyRunPatch,
    ApplyRunRepository,
    ApplyRunStatus,
    AtsUnsupportedError,
)
from job_tracker_api.domain.cover_letters import CoverLetter, CoverLetterRepository
from job_tracker_api.domain.jobs import JobRepository
from job_tracker_api.domain.portfolio import PortfolioRepository
from job_tracker_api.domain.portfolio_content import PortfolioBasics
from job_tracker_api.domain.profile_facts import ProfileFactRepository
from job_tracker_api.domain.resumes import ResumeContent, ResumeRepository
from job_tracker_api.domain.validation import (
    MAX_PAGE_SIZE,
    JobNotFoundError,
)
from job_tracker_api.services.apply_llm_cover import ApplyCoverLetterDrafter


class PortfolioBasicsRequiredError(RuntimeError):
    """Raised when no resume/portfolio basics exist to resolve answers."""


class ApplyRunProcessor:
    """Drives claimed runs through inspect and submit against the ATS."""

    def __init__(
        self,
        runs: ApplyRunRepository,
        applications: ApplicationRepository,
        jobs: JobRepository,
        resumes: ResumeRepository,
        cover_letters: CoverLetterRepository,
        facts: ProfileFactRepository,
        portfolio: PortfolioRepository,
        events: ApplicationEventRepository,
        ats: AtsGateway,
        *,
        answer_drafter: ApplyCoverLetterDrafter | None = None,
    ) -> None:
        self._runs = runs
        self._applications = applications
        self._jobs = jobs
        self._resumes = resumes
        self._cover_letters = cover_letters
        self._facts = facts
        self._portfolio = portfolio
        self._events = events
        self._ats = ats
        self._answer_drafter = answer_drafter

    def inspect_next(self) -> ApplyRun | None:
        """Worker step: claim a queued run, inspect its form, propose answers."""
        run = self._runs.claim_queued()
        if run is None:
            return None
        try:
            inspection = self._inspect_run(run)
        except AtsUnsupportedError as exc:
            return self._fail(run, ApplyRunStatus.NEEDS_HUMAN, str(exc))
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
                clear_error=True,
            ),
        )
        return updated if updated is not None else run

    def submit_next(self) -> ApplyRun | None:
        """Worker step: claim an approved run and submit it to the ATS."""
        run = self._runs.claim_approved()
        if run is None:
            return None
        try:
            outcome = self._submit_run(run)
        except AtsUnsupportedError as exc:
            return self._fail(run, ApplyRunStatus.NEEDS_HUMAN, str(exc))
        except Exception as exc:
            return self._fail(run, ApplyRunStatus.FAILED, str(exc))
        if outcome.submitted:
            updated = self._runs.update(
                run.id,
                ApplyRunPatch(
                    status=ApplyRunStatus.SUBMITTED,
                    result={"confirmation": outcome.confirmation} if outcome.confirmation else None,
                    submitted=True,
                    clear_error=True,
                ),
            )
            if updated is not None:
                self._mark_application_submitted(run)
            return updated if updated is not None else run
        return self._fail(
            run,
            ApplyRunStatus.FAILED,
            outcome.error or "ATS rejected the submission",
        )

    def _inspect_run(self, run: ApplyRun) -> AtsInspection:
        job = self._jobs.get(run.job_id)
        if job is None:
            raise JobNotFoundError(f"job {run.job_id} not found")
        return self._ats.inspect(run.provider, job.url)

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
        if self._answer_drafter is not None:
            job = self._jobs.get(run.job_id)
            if job is not None:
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
                if letter is not None:
                    artifacts[COVER_LETTER_FILENAME] = {
                        "contentType": RESUME_CONTENT_TYPE,
                        "text": letter,
                    }
        return answers, artifacts

    @staticmethod
    def _artifact_previews(
        resume: ResumeContent | None, cover_letter: CoverLetter | None
    ) -> dict[str, dict[str, str]]:
        """Snapshot the attachment payloads the reviewer is approving."""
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

    def _submit_run(self, run: ApplyRun) -> AtsSubmitResult:
        job = self._jobs.get(run.job_id)
        if job is None:
            raise JobNotFoundError(f"job {run.job_id} not found")
        answers = {
            key: answer.value
            for key, answer in run.proposed_answers.items()
            if answer.source is not ApplyAnswerSource.NONE and answer.value
        }
        return self._ats.submit(
            run.provider, job.url, answers=answers, files=self._submission_files(run)
        )

    def _submission_files(self, run: ApplyRun) -> dict[str, AtsFile]:
        """Generate attachments only for file fields the reviewer kept."""
        wanted = {
            run.proposed_answers[field.key].value
            for field in run.form_fields
            if field.kind is ApplyFormFieldKind.FILE
            and field.key in run.proposed_answers
            and run.proposed_answers[field.key].source is not ApplyAnswerSource.NONE
        }
        if not wanted:
            return {}
        resume = self._resumes.get_by_application(run.application_id)
        cover_letter = self._cover_letters.get_by_application(run.application_id)
        raw = submission_files(
            resume=resume.content if resume else None,
            cover_letter=cover_letter,
        )
        if COVER_LETTER_FILENAME not in raw:
            # AI-drafted letters live only in the reviewed artifact preview;
            # a persisted cover letter always wins over the draft.
            preview = run.artifacts.get(COVER_LETTER_FILENAME)
            text = preview.get("text") if isinstance(preview, dict) else None
            if isinstance(text, str) and text:
                raw[COVER_LETTER_FILENAME] = text.encode("utf-8")
        return {
            name: AtsFile(filename=name, content_type=RESUME_CONTENT_TYPE, data=data)
            for name, data in raw.items()
            if name in wanted
        }

    def _mark_application_submitted(self, run: ApplyRun) -> None:
        """Advance the application to ``applied`` after a successful submit."""
        application = self._applications.get(run.application_id)
        if application is None or application.status is not ApplicationStatus.SAVED:
            return
        self._applications.update(
            run.application_id,
            ApplicationPatch(
                status=ApplicationStatus.APPLIED,
                applied_at=datetime.now(UTC).date(),
            ),
        )
        self._resumes.mark_submitted(run.application_id)
        self._events.add(
            ApplicationEventDraft(
                application_id=run.application_id,
                kind=ApplicationEventKind.STATUS_CHANGED,
                payload={"from": ApplicationStatus.SAVED.value, "to": "applied"},
            )
        )
        self._events.add(
            ApplicationEventDraft(
                application_id=run.application_id,
                kind=ApplicationEventKind.APPLY_SUBMITTED,
                payload={"run_id": run.id},
            )
        )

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

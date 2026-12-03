"""Human review decisions for apply runs: approve / reject / edit / retry /
mark_submitted.

``mark_submitted`` records that the human submitted the application
themselves on the employer site — it never contacts the ATS.
"""

from __future__ import annotations

from collections.abc import Mapping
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
from job_tracker_api.domain.apply_forms import (
    APPLY_MAX_ANSWERS,
    ApplyAnswerSource,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import (
    ApplyReviewAction,
    ApplyRun,
    ApplyRunConflictError,
    ApplyRunNotFoundError,
    ApplyRunPatch,
    ApplyRunRepository,
    ApplyRunStatus,
    InvalidApplyRunTransitionError,
    require_transition,
)
from job_tracker_api.domain.resumes import ResumeRepository
from job_tracker_api.domain.validation import DomainValidationError
from job_tracker_api.services.apply_review_fill import (
    missing_required_answers,
    request_extension_fill,
    require_option_membership,
)


class ApplyRunReviewer:
    """Applies review actions to runs; owns the transition + event rules."""

    def __init__(
        self,
        runs: ApplyRunRepository,
        applications: ApplicationRepository,
        resumes: ResumeRepository,
        events: ApplicationEventRepository,
    ) -> None:
        self._runs = runs
        self._applications = applications
        self._resumes = resumes
        self._events = events

    def decide(
        self,
        run: ApplyRun,
        *,
        action: ApplyReviewAction,
        answers: Mapping[str, str] | None,
    ) -> ApplyRun:
        """Dispatch one review action against ``run``."""
        merged = self._merge_answers(run, answers) if answers else run.proposed_answers
        handled = self._dispatch(run, action, merged, had_answers=answers is not None)
        if handled is not None:
            return handled
        return self._retry(run)

    def _dispatch(
        self,
        run: ApplyRun,
        action: ApplyReviewAction,
        merged: Mapping[str, ProposedAnswer],
        *,
        had_answers: bool,
    ) -> ApplyRun | None:
        """Route non-retry actions; ``None`` falls through to ``_retry``."""
        if action is ApplyReviewAction.APPROVE:
            return self._approve(run, merged)
        if action is ApplyReviewAction.REJECT:
            return self._reject(run)
        if action is ApplyReviewAction.EDIT:
            return self._edit(run, merged, had_answers=had_answers)
        if action is ApplyReviewAction.MARK_SUBMITTED:
            return self._mark_submitted(run)
        if action is ApplyReviewAction.FILL_WITH_EXTENSION:
            return request_extension_fill(self._runs, self._events, run, merged)
        return None

    def _merge_answers(
        self, run: ApplyRun, answers: Mapping[str, str]
    ) -> dict[str, ProposedAnswer]:
        """Overlay human edits; empty string clears a proposed answer."""
        if len(answers) > APPLY_MAX_ANSWERS:
            raise DomainValidationError(f"answers must have at most {APPLY_MAX_ANSWERS} entries")
        known = {field.key for field in run.form_fields}
        merged = dict(run.proposed_answers)
        for key, raw_value in answers.items():
            if key not in known:
                raise DomainValidationError(f"unknown form field {key!r}")
            value = raw_value.strip()
            if not value:
                merged.pop(key, None)
            else:
                merged[key] = ProposedAnswer(value, ApplyAnswerSource.MANUAL, 1.0)
        return merged

    def _approve(self, run: ApplyRun, answers: Mapping[str, ProposedAnswer]) -> ApplyRun:
        require_transition(run.status, ApplyRunStatus.APPROVED)
        application = self._applications.get(run.application_id)
        if application is None or application.status is not ApplicationStatus.SAVED:
            raise ApplyRunConflictError(
                "application already left 'saved' — it was likely submitted manually"
            )
        missing = missing_required_answers(run.form_fields, answers)
        if missing:
            raise DomainValidationError(f"required fields unanswered: {', '.join(missing[:10])}")
        require_option_membership(run.form_fields, answers)
        updated = self._runs.update(
            run.id,
            ApplyRunPatch(
                status=ApplyRunStatus.APPROVED,
                proposed_answers=answers,
                clear_error=True,
            ),
        )
        if updated is None:
            raise ApplyRunNotFoundError(f"apply run {run.id} not found")
        self._events.add(
            ApplicationEventDraft(
                application_id=run.application_id,
                kind=ApplicationEventKind.APPLY_APPROVED,
                payload={"run_id": run.id},
            )
        )
        return updated

    def _reject(self, run: ApplyRun) -> ApplyRun:
        require_transition(run.status, ApplyRunStatus.SKIPPED)
        updated = self._runs.update(run.id, ApplyRunPatch(status=ApplyRunStatus.SKIPPED))
        if updated is None:
            raise ApplyRunNotFoundError(f"apply run {run.id} not found")
        self._events.add(
            ApplicationEventDraft(
                application_id=run.application_id,
                kind=ApplicationEventKind.APPLY_REJECTED,
                payload={"run_id": run.id},
            )
        )
        return updated

    def _edit(
        self,
        run: ApplyRun,
        answers: Mapping[str, ProposedAnswer],
        *,
        had_answers: bool,
    ) -> ApplyRun:
        if run.status is ApplyRunStatus.NEEDS_HUMAN and had_answers:
            require_transition(run.status, ApplyRunStatus.READY_FOR_REVIEW)
            status = ApplyRunStatus.READY_FOR_REVIEW
        elif run.status is ApplyRunStatus.READY_FOR_REVIEW:
            status = run.status
        else:
            raise InvalidApplyRunTransitionError(
                f"apply run cannot be edited while {run.status.value}"
            )
        updated = self._runs.update(
            run.id,
            ApplyRunPatch(status=status, proposed_answers=answers, clear_error=True),
        )
        if updated is None:
            raise ApplyRunNotFoundError(f"apply run {run.id} not found")
        return updated

    def _mark_submitted(self, run: ApplyRun) -> ApplyRun:
        """Record that the human submitted the application themselves.

        ``approved`` and ``filled`` runs qualify — approval (or a
        completed extension fill) is the review gate — and no ATS
        endpoint is ever contacted.
        """
        require_transition(run.status, ApplyRunStatus.SUBMITTED)
        updated = self._runs.update(
            run.id,
            ApplyRunPatch(
                status=ApplyRunStatus.SUBMITTED,
                # Merge, don't overwrite: inspect-time metadata such as
                # ``formSource`` must survive the terminal transition.
                result={**dict(run.result or {}), "submittedBy": "manual"},
                submitted=True,
                clear_error=True,
            ),
        )
        if updated is None:
            raise ApplyRunNotFoundError(f"apply run {run.id} not found")
        self._advance_application(run)
        return updated

    def _advance_application(self, run: ApplyRun) -> None:
        """Move a ``saved`` application to ``applied`` after manual submit."""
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
                payload={"run_id": run.id, "via": "manual"},
            )
        )

    def _retry(self, run: ApplyRun) -> ApplyRun:
        require_transition(run.status, ApplyRunStatus.QUEUED)
        updated = self._runs.update(
            run.id, ApplyRunPatch(status=ApplyRunStatus.QUEUED, clear_error=True)
        )
        if updated is None:
            raise ApplyRunNotFoundError(f"apply run {run.id} not found")
        return updated

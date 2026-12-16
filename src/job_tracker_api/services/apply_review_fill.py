"""Extension-fill review path: ``fill_with_extension`` decision + shared
answer-check helpers.

Split from ``apply_review`` to keep modules under the length cap. The
helpers are also used by the approve path; ``request_extension_fill`` is
the review decision that hands a run to the browser extension
(``ready_for_review``/``needs_human`` -> ``awaiting_fill``). See ADR 0039.
"""

from __future__ import annotations

from collections.abc import Mapping

from job_tracker_api.domain.application_events import (
    ApplicationEventDraft,
    ApplicationEventKind,
    ApplicationEventRepository,
)
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import (
    ApplyRun,
    ApplyRunNotFoundError,
    ApplyRunPatch,
    ApplyRunRepository,
    ApplyRunStatus,
    require_transition,
)
from job_tracker_api.domain.validation import DomainValidationError


def missing_required_answers(
    fields: tuple[ApplyFormField, ...], answers: Mapping[str, ProposedAnswer]
) -> list[str]:
    return [
        field.key
        for field in fields
        if field.required
        and (field.key not in answers or answers[field.key].source is ApplyAnswerSource.NONE)
    ]


def _check_option_answer(key: str, options: tuple[str, ...], answer: ProposedAnswer | None) -> None:
    if answer is None or answer.source is ApplyAnswerSource.NONE:
        return
    parts = [part.strip() for part in answer.value.split(",")]
    invalid = [part for part in parts if part not in options]
    if invalid:
        raise DomainValidationError(f"answer for {key!r} is not one of the allowed options")


def require_option_membership(
    fields: tuple[ApplyFormField, ...], answers: Mapping[str, ProposedAnswer]
) -> None:
    """Reject answers outside a select field's declared options."""
    options_by_key = {field.key: field.options for field in fields if field.options}
    for key, options in options_by_key.items():
        _check_option_answer(key, options, answers.get(key))


def request_extension_fill(
    runs: ApplyRunRepository,
    events: ApplicationEventRepository,
    run: ApplyRun,
    answers: Mapping[str, ProposedAnswer],
) -> ApplyRun:
    """Hand the run to the browser extension: -> ``awaiting_fill``.

    This is the review decision for the extension path — it replaces
    ``approve`` because the human reviews the filled form in the
    browser before submitting (ADR 0039). Required-field and
    option-membership checks still apply so the extension never
    starts from an incomplete packet.
    """
    require_transition(run.status, ApplyRunStatus.AWAITING_FILL)
    missing = missing_required_answers(run.form_fields, answers)
    if missing:
        raise DomainValidationError(f"required fields unanswered: {', '.join(missing[:10])}")
    require_option_membership(run.form_fields, answers)
    updated = runs.update(
        run.id,
        ApplyRunPatch(
            status=ApplyRunStatus.AWAITING_FILL,
            proposed_answers=answers,
            clear_error=True,
        ),
    )
    if updated is None:
        raise ApplyRunNotFoundError(f"apply run {run.id} not found")
    events.add(
        ApplicationEventDraft(
            application_id=run.application_id,
            kind=ApplicationEventKind.APPLY_FILL_REQUESTED,
            payload={"run_id": run.id},
        )
    )
    return updated

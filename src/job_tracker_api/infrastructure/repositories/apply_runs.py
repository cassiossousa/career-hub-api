"""Apply-run persistence."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    ApplyProvider,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import (
    APPLY_RUN_ERROR_MAX_LENGTH,
    ApplyRun,
    ApplyRunDraft,
    ApplyRunPatch,
    ApplyRunStatus,
    is_active_status,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    ApplyRunId,
    JobId,
)
from job_tracker_api.infrastructure.models import ApplyRunModel
from job_tracker_api.infrastructure.resilience import retry_read

_ACTIVE_STATUS_VALUES = tuple(status.value for status in ApplyRunStatus if is_active_status(status))


class SqlAlchemyApplyRunRepository:
    """``apply_runs`` table persistence."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, draft: ApplyRunDraft) -> ApplyRun:
        model = ApplyRunModel(
            application_id=int(draft.application_id),
            job_id=int(draft.job_id),
            status=ApplyRunStatus.QUEUED.value,
            provider=draft.provider.value,
        )
        self._session.add(model)
        self._session.flush()
        return self._to_domain(model)

    @retry_read
    def get(self, run_id: ApplyRunId) -> ApplyRun | None:
        row = self._session.scalar(select(ApplyRunModel).where(ApplyRunModel.id == int(run_id)))
        return self._to_domain(row) if row is not None else None

    @retry_read
    def get_active_for_application(self, application_id: ApplicationId) -> ApplyRun | None:
        row = self._session.scalar(
            select(ApplyRunModel)
            .where(
                ApplyRunModel.application_id == int(application_id),
                ApplyRunModel.status.in_(_ACTIVE_STATUS_VALUES),
            )
            .order_by(ApplyRunModel.created_at.desc())
            .limit(1)
        )
        return self._to_domain(row) if row is not None else None

    @retry_read
    def list_by(
        self,
        *,
        status: ApplyRunStatus | None,
        application_id: ApplicationId | None,
        limit: int,
        offset: int,
    ) -> tuple[list[ApplyRun], int]:
        stmt = select(ApplyRunModel)
        count_stmt = select(func.count()).select_from(ApplyRunModel)
        if status is not None:
            stmt = stmt.where(ApplyRunModel.status == status.value)
            count_stmt = count_stmt.where(ApplyRunModel.status == status.value)
        if application_id is not None:
            stmt = stmt.where(ApplyRunModel.application_id == int(application_id))
            count_stmt = count_stmt.where(ApplyRunModel.application_id == int(application_id))
        total = self._session.scalar(count_stmt)
        rows = self._session.scalars(
            stmt.order_by(ApplyRunModel.created_at.desc(), ApplyRunModel.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    def claim_queued(self) -> ApplyRun | None:
        """Claim the oldest queued run; ``FOR UPDATE SKIP LOCKED`` is safe
        under concurrent workers (same pattern as ingestion batches)."""
        row = self._session.scalar(
            select(ApplyRunModel)
            .where(ApplyRunModel.status == ApplyRunStatus.QUEUED.value)
            .order_by(ApplyRunModel.created_at.asc(), ApplyRunModel.id.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        return self._claim(row, ApplyRunStatus.INSPECTING)

    def claim_approved(self) -> ApplyRun | None:
        """Claim the oldest approved run for submission."""
        row = self._session.scalar(
            select(ApplyRunModel)
            .where(ApplyRunModel.status == ApplyRunStatus.APPROVED.value)
            .order_by(ApplyRunModel.created_at.asc(), ApplyRunModel.id.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        return self._claim(row, ApplyRunStatus.SUBMITTING)

    def _claim(self, row: ApplyRunModel | None, target: ApplyRunStatus) -> ApplyRun | None:
        if row is None:
            return None
        row.status = target.value
        row.attempt = int(row.attempt) + 1
        row.updated_at = datetime.now(UTC)
        self._session.flush()
        return self._to_domain(row)

    def update(self, run_id: ApplyRunId, patch: ApplyRunPatch) -> ApplyRun | None:
        model = self._session.scalar(
            select(ApplyRunModel).where(ApplyRunModel.id == int(run_id)).with_for_update()
        )
        if model is None:
            return None
        if patch.status is not None:
            model.status = patch.status.value
        if patch.form_fields is not None:
            model.form_fields = [_field_to_json(field) for field in patch.form_fields]
        if patch.proposed_answers is not None:
            model.proposed_answers = {
                key: _answer_to_json(answer) for key, answer in patch.proposed_answers.items()
            }
        if patch.result is not None:
            model.result = dict(patch.result)
        if patch.artifacts is not None:
            model.artifacts = dict(patch.artifacts)
        if patch.clear_error:
            model.error = None
        elif patch.error is not None:
            model.error = patch.error[:APPLY_RUN_ERROR_MAX_LENGTH]
        if patch.submitted:
            model.submitted_at = datetime.now(UTC)
        model.updated_at = datetime.now(UTC)
        self._session.flush()
        return self._to_domain(model)

    @staticmethod
    def _to_domain(model: ApplyRunModel) -> ApplyRun:
        return ApplyRun(
            id=ApplyRunId(int(model.id)),
            application_id=ApplicationId(int(model.application_id)),
            job_id=JobId(int(model.job_id)),
            status=ApplyRunStatus(model.status),
            provider=ApplyProvider(model.provider),
            attempt=int(model.attempt),
            form_fields=tuple(_field_from_json(item) for item in model.form_fields),
            proposed_answers={
                key: _answer_from_json(value)
                for key, value in model.proposed_answers.items()
                if isinstance(value, dict)
            },
            result=dict(model.result) if model.result is not None else None,
            artifacts=dict(model.artifacts),
            error=model.error,
            created_at=model.created_at,
            updated_at=model.updated_at,
            submitted_at=model.submitted_at,
        )


def _field_to_json(field: ApplyFormField) -> dict[str, object]:
    return {
        "key": field.key,
        "label": field.label,
        "kind": field.kind.value,
        "required": field.required,
        "options": list(field.options),
        "section": field.section,
    }


def _field_from_json(item: object) -> ApplyFormField:
    if not isinstance(item, dict):
        raise ValueError("apply_runs.form_fields entries must be objects")
    options = item.get("options")
    section = item.get("section")
    return ApplyFormField(
        key=str(item["key"]),
        label=str(item["label"]),
        kind=ApplyFormFieldKind(str(item.get("kind", "unknown"))),
        required=bool(item.get("required", False)),
        options=tuple(str(option) for option in options) if isinstance(options, list) else (),
        section=str(section) if section is not None else None,
    )


def _answer_to_json(answer: ProposedAnswer) -> dict[str, object]:
    return {"value": answer.value, "source": answer.source.value, "confidence": answer.confidence}


def _answer_from_json(item: object) -> ProposedAnswer:
    if not isinstance(item, Mapping):
        raise ValueError("apply_runs.proposed_answers entries must be objects")
    return ProposedAnswer(
        value=str(item["value"]),
        source=ApplyAnswerSource(str(item.get("source", "none"))),
        confidence=float(item.get("confidence", 1.0)),
    )

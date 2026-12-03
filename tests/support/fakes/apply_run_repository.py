"""In-memory ApplyRunRepository."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.apply_forms import ApplyProvider
from job_tracker_api.domain.apply_runs import (
    ApplyRun,
    ApplyRunDraft,
    ApplyRunPatch,
    ApplyRunStatus,
    is_active_status,
)
from job_tracker_api.domain.validation import ApplicationId, ApplyRunId
from tests.support.fakes.builders import NOW
from tests.support.fakes.patching import pick, pick_clear


class FakeApplyRunRepository:
    def __init__(self) -> None:
        self.runs: list[ApplyRun] = []
        self._next_id = 1

    def add(self, draft: ApplyRunDraft) -> ApplyRun:
        self._next_id += 1
        run = ApplyRun(
            id=ApplyRunId(self._next_id),
            application_id=draft.application_id,
            job_id=draft.job_id,
            status=ApplyRunStatus.QUEUED,
            provider=ApplyProvider(draft.provider),
            created_at=NOW,
            updated_at=NOW,
        )
        self.runs.append(run)
        return run

    def get(self, run_id: ApplyRunId) -> ApplyRun | None:
        return next((r for r in self.runs if r.id == run_id), None)

    def get_active_for_application(self, application_id: ApplicationId) -> ApplyRun | None:
        return next(
            (
                r
                for r in reversed(self.runs)
                if r.application_id == application_id and is_active_status(r.status)
            ),
            None,
        )

    def list_by(
        self,
        *,
        status: ApplyRunStatus | None,
        application_id: ApplicationId | None,
        limit: int,
        offset: int,
    ) -> tuple[list[ApplyRun], int]:
        rows = list(reversed(self.runs))
        if status is not None:
            rows = [r for r in rows if r.status is status]
        if application_id is not None:
            rows = [r for r in rows if r.application_id == application_id]
        return rows[offset : offset + limit], len(rows)

    def claim_queued(self) -> ApplyRun | None:
        return self._claim(ApplyRunStatus.QUEUED, ApplyRunStatus.INSPECTING)

    def _claim(self, source: ApplyRunStatus, target: ApplyRunStatus) -> ApplyRun | None:
        for index, run in enumerate(self.runs):
            if run.status is source:
                claimed = replace(run, status=target, attempt=run.attempt + 1, updated_at=NOW)
                self.runs[index] = claimed
                return claimed
        return None

    def update(self, run_id: ApplyRunId, patch: ApplyRunPatch) -> ApplyRun | None:
        run = self.get(run_id)
        if run is None:
            return None
        updated = replace(
            run,
            updated_at=NOW,
            status=pick(patch.status, run.status),
            form_fields=pick(patch.form_fields, run.form_fields),
            proposed_answers=pick(patch.proposed_answers, run.proposed_answers),
            result=pick(patch.result, run.result),
            artifacts=pick(patch.artifacts, run.artifacts),
            error=pick_clear(patch.error, run.error, clear=patch.clear_error),
            submitted_at=NOW if patch.submitted else run.submitted_at,
        )
        self.runs = [updated if r.id == run_id else r for r in self.runs]
        return updated

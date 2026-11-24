"""In-memory ApplicationRepository."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from job_tracker_api.domain.applications import (
    Application,
    ApplicationDraft,
    ApplicationFollowUpFilter,
    ApplicationPatch,
    ApplicationStatus,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    DuplicateJobError,
    JobId,
    PortfolioId,
)
from tests.support.fakes.builders import NOW


class FakeApplicationRepository:
    def __init__(self) -> None:
        self.apps: list[Application] = []
        self._next_id = 1

    def list_by(
        self,
        *,
        status: ApplicationStatus | None,
        job_id: JobId | None,
        tag: str | None,
        follow_up: ApplicationFollowUpFilter | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Application], int]:
        rows = self.apps
        if status is not None:
            rows = [a for a in rows if a.status is status]
        if job_id is not None:
            rows = [a for a in rows if a.job_id == job_id]
        if tag is not None:
            rows = [a for a in rows if tag in a.tags]
        if follow_up is ApplicationFollowUpFilter.DUE:
            rows = [a for a in rows if a.follow_up_at is not None and a.follow_up_at <= NOW]
        elif follow_up is ApplicationFollowUpFilter.UPCOMING:
            rows = [a for a in rows if a.follow_up_at is not None and a.follow_up_at > NOW]
        return rows[offset : offset + limit], len(rows)

    def get(self, application_id: ApplicationId) -> Application | None:
        return next((a for a in self.apps if a.id == application_id), None)

    def get_by_job(self, job_id: JobId) -> Application | None:
        return next((a for a in self.apps if a.job_id == job_id), None)

    def list_by_job_ids(self, job_ids: tuple[JobId, ...]) -> dict[JobId, Application]:
        wanted = set(job_ids)
        return {a.job_id: a for a in self.apps if a.job_id in wanted}

    def list_by_ids(self, ids: tuple[ApplicationId, ...]) -> list[Application]:
        wanted = set(ids)
        return [a for a in self.apps if a.id in wanted]

    def list_follow_ups(self, start: datetime, end: datetime) -> list[Application]:
        rows = [
            a for a in self.apps if a.follow_up_at is not None and start <= a.follow_up_at < end
        ]
        rows.sort(key=lambda a: (a.follow_up_at or NOW, a.id))
        return rows

    def add(self, draft: ApplicationDraft, portfolio_id: PortfolioId) -> Application:
        if self.get_by_job(draft.job_id) is not None:
            raise DuplicateJobError("job already has an application")
        self._next_id += 1
        app = Application(
            id=ApplicationId(self._next_id),
            job_id=draft.job_id,
            portfolio_id=portfolio_id,
            status=draft.status,
            notes=draft.notes,
            applied_at=draft.applied_at,
            follow_up_at=draft.follow_up_at,
            status_changed_at=NOW,
            created_at=NOW,
            updated_at=NOW,
            tags=draft.tags,
        )
        self.apps.append(app)
        return app

    def update(self, application_id: ApplicationId, patch: ApplicationPatch) -> Application | None:
        app = self.get(application_id)
        if app is None:
            return None
        follow_up_at = app.follow_up_at
        if patch.clear_follow_up:
            follow_up_at = None
        elif patch.follow_up_at is not None:
            follow_up_at = patch.follow_up_at
        updated = replace(
            app,
            updated_at=NOW,
            status=patch.status if patch.status is not None else app.status,
            notes=app.notes if patch.notes is None else patch.notes,
            applied_at=(app.applied_at if patch.applied_at is None else patch.applied_at),
            follow_up_at=follow_up_at,
            tags=app.tags if patch.tags is None else patch.tags,
        )
        self.apps = [updated if a.id == application_id else a for a in self.apps]
        return updated

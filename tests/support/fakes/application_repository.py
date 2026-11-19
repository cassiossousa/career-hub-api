"""In-memory ApplicationRepository."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.applications import (
    Application,
    ApplicationDraft,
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
        limit: int,
        offset: int,
    ) -> tuple[list[Application], int]:
        return self.apps[offset : offset + limit], len(self.apps)

    def get(self, application_id: ApplicationId) -> Application | None:
        return next((a for a in self.apps if a.id == application_id), None)

    def get_by_job(self, job_id: JobId) -> Application | None:
        return next((a for a in self.apps if a.job_id == job_id), None)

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
            status_changed_at=NOW,
            created_at=NOW,
        )
        self.apps.append(app)
        return app

    def update(self, application_id: ApplicationId, patch: ApplicationPatch) -> Application | None:
        app = self.get(application_id)
        if app is None:
            return None
        updated = replace(
            app,
            status=patch.status if patch.status is not None else app.status,
            notes=app.notes if patch.notes is None else patch.notes,
            applied_at=(app.applied_at if patch.applied_at is None else patch.applied_at),
        )
        self.apps = [updated if a.id == application_id else a for a in self.apps]
        return updated

"""In-memory ApplicationRepository."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from job_tracker_api.domain.applications import (
    Application,
    ApplicationDraft,
    ApplicationFilter,
    ApplicationFollowUpFilter,
    ApplicationPatch,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    DuplicateJobError,
    JobId,
    PortfolioId,
)
from tests.support.fakes.builders import NOW
from tests.support.fakes.patching import pick, pick_clear


def _follow_up_matches(
    follow_up_at: datetime | None, follow_up: ApplicationFollowUpFilter | None
) -> bool:
    if follow_up is ApplicationFollowUpFilter.DUE:
        return follow_up_at is not None and follow_up_at <= NOW
    if follow_up is ApplicationFollowUpFilter.UPCOMING:
        return follow_up_at is not None and follow_up_at > NOW
    return True


def _app_matches(app: Application, filters: ApplicationFilter) -> bool:
    checks = (
        filters.status is None or app.status is filters.status,
        filters.job_id is None or app.job_id == filters.job_id,
        filters.tag is None or filters.tag in app.tags,
    )
    return all(checks) and _follow_up_matches(app.follow_up_at, filters.follow_up)


class FakeApplicationRepository:
    def __init__(self) -> None:
        self.apps: list[Application] = []
        self._next_id = 1

    def list_by(
        self,
        *,
        filters: ApplicationFilter,
        limit: int,
        offset: int,
    ) -> tuple[list[Application], int]:
        rows = [a for a in self.apps if _app_matches(a, filters)]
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
        updated = replace(
            app,
            updated_at=NOW,
            status=pick(patch.status, app.status),
            notes=pick(patch.notes, app.notes),
            applied_at=pick(patch.applied_at, app.applied_at),
            follow_up_at=pick_clear(
                patch.follow_up_at, app.follow_up_at, clear=patch.clear_follow_up
            ),
            tags=pick(patch.tags, app.tags),
        )
        self.apps = [updated if a.id == application_id else a for a in self.apps]
        return updated

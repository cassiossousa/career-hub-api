"""In-memory IngestionRunRepository."""

from __future__ import annotations

from job_tracker_api.domain.ingestion import (
    IngestionRun,
    IngestionRunDraft,
)
from job_tracker_api.domain.validation import IngestionRunId
from tests.support.fakes.builders import NOW


class FakeIngestionRunRepository:
    def __init__(self) -> None:
        self.runs: list[IngestionRun] = []
        self._next_id = 1

    def add(self, draft: IngestionRunDraft) -> IngestionRun:
        self._next_id += 1
        run = IngestionRun(
            id=IngestionRunId(self._next_id),
            source=draft.source,
            status=draft.status,
            fetched=draft.fetched,
            inserted=draft.inserted,
            updated=draft.updated,
            failed=draft.failed,
            error=draft.error,
            started_at=draft.started_at,
            finished_at=draft.finished_at,
            created_at=NOW,
        )
        self.runs.append(run)
        return run

    def get(self, run_id: IngestionRunId) -> IngestionRun | None:
        return next((r for r in self.runs if r.id == run_id), None)

    def list_all(self, *, limit: int, offset: int) -> tuple[list[IngestionRun], int]:
        rows = sorted(
            self.runs,
            key=lambda r: (r.started_at, r.id),
            reverse=True,
        )
        return rows[offset : offset + limit], len(rows)

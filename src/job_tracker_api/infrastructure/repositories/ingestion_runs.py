"""Ingestion-run persistence."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.ingestion import (
    IngestionRun,
    IngestionRunDraft,
    IngestionRunStatus,
)
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.domain.validation import IngestionRunId
from job_tracker_api.infrastructure.models import IngestionRunModel
from job_tracker_api.infrastructure.repositories._common import flush_translating_errors
from job_tracker_api.infrastructure.resilience import retry_read


class SqlAlchemyIngestionRunRepository:
    """Ingestion-run audit persistence."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, draft: IngestionRunDraft) -> IngestionRun:
        model = IngestionRunModel(
            source=draft.source.value,
            status=draft.status.value,
            fetched=draft.fetched,
            inserted=draft.inserted,
            updated=draft.updated,
            failed=draft.failed,
            error=draft.error,
            started_at=draft.started_at,
            finished_at=draft.finished_at,
        )
        self._session.add(model)
        flush_translating_errors(
            self._session, constraint_message="ingestion run violates a data constraint"
        )
        return self._to_domain(model)

    @retry_read
    def get(self, run_id: IngestionRunId) -> IngestionRun | None:
        row = self._session.get(IngestionRunModel, int(run_id))
        return self._to_domain(row) if row is not None else None

    @retry_read
    def list_all(self, *, limit: int, offset: int) -> tuple[list[IngestionRun], int]:
        stmt = (
            select(IngestionRunModel)
            .order_by(IngestionRunModel.started_at.desc(), IngestionRunModel.id.desc())
            .limit(limit)
            .offset(offset)
        )
        total = self._session.scalar(select(func.count()).select_from(IngestionRunModel))
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    @staticmethod
    def _to_domain(model: IngestionRunModel) -> IngestionRun:
        return IngestionRun(
            id=IngestionRunId(model.id),
            source=JobSource(model.source),
            status=IngestionRunStatus(model.status),
            fetched=model.fetched,
            inserted=model.inserted,
            updated=model.updated,
            failed=model.failed,
            error=model.error,
            started_at=model.started_at,
            finished_at=model.finished_at,
            created_at=model.created_at,
        )

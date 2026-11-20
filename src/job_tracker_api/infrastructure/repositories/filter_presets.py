"""Filter-preset persistence."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.filter_presets import (
    FilterPreset,
    FilterPresetDraft,
    FilterPresetPatch,
    FilterPresetScope,
)
from job_tracker_api.domain.validation import FilterPresetId
from job_tracker_api.infrastructure.models import FilterPresetModel
from job_tracker_api.infrastructure.repositories._common import flush_translating_errors
from job_tracker_api.infrastructure.resilience import retry_read


class SqlAlchemyFilterPresetRepository:
    """Filter-preset persistence; name uniqueness enforced by the DB."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def list_all(self, *, limit: int, offset: int) -> tuple[list[FilterPreset], int]:
        stmt = select(FilterPresetModel).order_by(
            FilterPresetModel.name.asc(), FilterPresetModel.id.asc()
        )
        total = self._session.scalar(select(func.count()).select_from(FilterPresetModel))
        rows = self._session.scalars(stmt.limit(limit).offset(offset)).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    @retry_read
    def get(self, preset_id: FilterPresetId) -> FilterPreset | None:
        row = self._session.get(FilterPresetModel, int(preset_id))
        return self._to_domain(row) if row is not None else None

    def add(self, draft: FilterPresetDraft) -> FilterPreset:
        model = FilterPresetModel(
            name=draft.name,
            scope=draft.scope.value,
            payload=dict(draft.payload),
        )
        self._session.add(model)
        flush_translating_errors(
            self._session, duplicate_message="filter preset name already exists"
        )
        return self._to_domain(model)

    def update(self, preset_id: FilterPresetId, patch: FilterPresetPatch) -> FilterPreset | None:
        model = self._session.get(FilterPresetModel, int(preset_id), with_for_update=True)
        if model is None:
            return None
        if patch.name is not None:
            model.name = patch.name
        if patch.scope is not None:
            model.scope = patch.scope.value
        if patch.payload is not None:
            model.payload = dict(patch.payload)
        model.updated_at = datetime.now(UTC)
        flush_translating_errors(
            self._session,
            duplicate_message="filter preset name already exists",
            constraint_message="filter preset violates a data constraint",
        )
        return self._to_domain(model)

    def delete(self, preset_id: FilterPresetId) -> bool:
        model = self._session.get(FilterPresetModel, int(preset_id), with_for_update=True)
        if model is None:
            return False
        self._session.delete(model)
        self._session.flush()
        return True

    @staticmethod
    def _to_domain(model: FilterPresetModel) -> FilterPreset:
        return FilterPreset(
            id=FilterPresetId(model.id),
            name=model.name,
            scope=FilterPresetScope(model.scope),
            payload=dict(model.payload),
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

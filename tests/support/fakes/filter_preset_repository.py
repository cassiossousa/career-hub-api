"""In-memory FilterPresetRepository."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.filter_presets import (
    FilterPreset,
    FilterPresetConflictError,
    FilterPresetDraft,
    FilterPresetPatch,
)
from job_tracker_api.domain.validation import FilterPresetId
from tests.support.fakes.builders import NOW


class FakeFilterPresetRepository:
    def __init__(self) -> None:
        self.presets: list[FilterPreset] = []
        self._next_id = 1

    def list_all(self, *, limit: int, offset: int) -> tuple[list[FilterPreset], int]:
        rows = sorted(self.presets, key=lambda p: (p.name, p.id))
        return rows[offset : offset + limit], len(rows)

    def get(self, preset_id: FilterPresetId) -> FilterPreset | None:
        return next((p for p in self.presets if p.id == preset_id), None)

    def add(self, draft: FilterPresetDraft) -> FilterPreset:
        if any(p.name == draft.name for p in self.presets):
            raise FilterPresetConflictError("filter preset name already exists")
        self._next_id += 1
        preset = FilterPreset(
            id=FilterPresetId(self._next_id),
            name=draft.name,
            scope=draft.scope,
            payload=dict(draft.payload),
            created_at=NOW,
            updated_at=NOW,
        )
        self.presets.append(preset)
        return preset

    def update(self, preset_id: FilterPresetId, patch: FilterPresetPatch) -> FilterPreset | None:
        preset = self.get(preset_id)
        if preset is None:
            return None
        if patch.name is not None and any(
            p.name == patch.name and p.id != preset_id for p in self.presets
        ):
            raise FilterPresetConflictError("filter preset name already exists")
        updated = replace(
            preset,
            name=preset.name if patch.name is None else patch.name,
            scope=preset.scope if patch.scope is None else patch.scope,
            payload=preset.payload if patch.payload is None else dict(patch.payload),
            updated_at=NOW,
        )
        self.presets = [updated if p.id == preset_id else p for p in self.presets]
        return updated

    def delete(self, preset_id: FilterPresetId) -> bool:
        before = len(self.presets)
        self.presets = [p for p in self.presets if p.id != preset_id]
        return len(self.presets) < before

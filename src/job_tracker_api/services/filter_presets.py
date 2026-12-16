"""Filter-preset service: named, scoped blobs of list-filter parameters."""

from __future__ import annotations

from job_tracker_api.domain.filter_presets import (
    FilterPreset,
    FilterPresetDraft,
    FilterPresetNotFoundError,
    FilterPresetPatch,
    FilterPresetRepository,
)
from job_tracker_api.domain.validation import FilterPresetId


def _merged_draft(existing: FilterPreset, patch: FilterPresetPatch) -> FilterPresetDraft:
    """Effective post-patch state, re-validated through the draft rules."""
    return FilterPresetDraft(
        name=patch.name if patch.name is not None else existing.name,
        scope=patch.scope if patch.scope is not None else existing.scope,
        payload=dict(patch.payload if patch.payload is not None else existing.payload),
    )


class FilterPresetService:
    """CRUD for saved filter presets; payloads are validated in the domain."""

    def __init__(self, presets: FilterPresetRepository) -> None:
        self._presets = presets

    def list_presets(self, *, limit: int, offset: int) -> tuple[list[FilterPreset], int]:
        return self._presets.list_all(limit=limit, offset=offset)

    def get_preset(self, preset_id: FilterPresetId) -> FilterPreset:
        preset = self._presets.get(preset_id)
        if preset is None:
            raise FilterPresetNotFoundError(f"filter preset {preset_id} not found")
        return preset

    def create_preset(self, draft: FilterPresetDraft) -> FilterPreset:
        return self._presets.add(draft)

    def update_preset(self, preset_id: FilterPresetId, patch: FilterPresetPatch) -> FilterPreset:
        existing = self._presets.get(preset_id)
        if existing is None:
            raise FilterPresetNotFoundError(f"filter preset {preset_id} not found")
        if patch.scope is not None or patch.payload is not None:
            # Re-validate the merged state so a scope change can't strand
            # payload keys that are invalid for the new scope.
            _merged_draft(existing, patch)
        updated = self._presets.update(preset_id, patch)
        if updated is None:
            raise FilterPresetNotFoundError(f"filter preset {preset_id} not found")
        return updated

    def delete_preset(self, preset_id: FilterPresetId) -> None:
        if not self._presets.delete(preset_id):
            raise FilterPresetNotFoundError(f"filter preset {preset_id} not found")

"""Duplicate-opening scan response schemas (ADR 0036)."""

from __future__ import annotations

from job_tracker_api.api.schemas.common import ApiModel, JsonInt


class DuplicateGroupSchema(ApiModel):
    """One cluster of likely-duplicate postings across sources."""

    canonical_key: str
    job_ids: tuple[JsonInt, ...]


class DuplicateGroupListResponse(ApiModel):
    groups: tuple[DuplicateGroupSchema, ...]

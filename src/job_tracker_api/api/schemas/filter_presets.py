"""Filter-preset request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import ApiModel, str_enum
from job_tracker_api.domain.filter_presets import (
    MAX_PRESET_PAYLOAD_KEYS,
    PRESET_NAME_MAX_LENGTH,
    FilterPresetScope,
)

# Payload values are flat JSON scalars (strings, ints, bools, null, or
# string lists) — the whitelist of keys per scope is enforced in the domain.
PayloadValue = str | int | bool | list[str] | None
PayloadDict = dict[str, PayloadValue]

_SCOPE_FIELD = Annotated[FilterPresetScope, BeforeValidator(str_enum(FilterPresetScope))]
_SCOPE_OPTIONAL_FIELD = Annotated[
    FilterPresetScope | None, BeforeValidator(str_enum(FilterPresetScope))
]


class FilterPresetCreate(ApiModel):
    name: str = Field(min_length=1, max_length=PRESET_NAME_MAX_LENGTH)
    scope: _SCOPE_FIELD
    payload: PayloadDict = Field(default_factory=dict, max_length=MAX_PRESET_PAYLOAD_KEYS)


class FilterPresetPatch(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=PRESET_NAME_MAX_LENGTH)
    scope: _SCOPE_OPTIONAL_FIELD = None
    payload: PayloadDict | None = Field(default=None, max_length=MAX_PRESET_PAYLOAD_KEYS)


class FilterPresetResponse(ApiModel):
    id: int
    name: str
    scope: FilterPresetScope
    payload: PayloadDict
    created_at: datetime
    updated_at: datetime


class FilterPresetListResponse(ApiModel):
    presets: list[FilterPresetResponse]
    total: int

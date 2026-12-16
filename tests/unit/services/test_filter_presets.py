"""Service tests for filter presets."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.filter_presets import (
    FilterPresetDraft,
    FilterPresetNotFoundError,
    FilterPresetPatch,
    FilterPresetScope,
)
from job_tracker_api.domain.validation import DomainValidationError, FilterPresetId
from job_tracker_api.services.filter_presets import FilterPresetService
from tests.support.fakes import FakeFilterPresetRepository


def _service() -> tuple[FilterPresetService, FakeFilterPresetRepository]:
    repo = FakeFilterPresetRepository()
    return FilterPresetService(repo), repo


def _draft(name: str = "preset") -> FilterPresetDraft:
    return FilterPresetDraft(
        name=name,
        scope=FilterPresetScope.JOBS,
        payload={"remoteOnly": True},
    )


def test_create_and_get() -> None:
    service, _ = _service()
    created = service.create_preset(_draft())
    fetched = service.get_preset(created.id)
    assert fetched.name == "preset"
    assert fetched.payload == {"remoteOnly": True}


def test_get_missing_raises() -> None:
    service, _ = _service()
    with pytest.raises(FilterPresetNotFoundError):
        service.get_preset(FilterPresetId(999))


def test_list_orders_by_name() -> None:
    service, _ = _service()
    service.create_preset(_draft("b-preset"))
    service.create_preset(_draft("a-preset"))
    presets, total = service.list_presets(limit=10, offset=0)
    assert total == 2
    assert [p.name for p in presets] == ["a-preset", "b-preset"]


def test_update_name_only() -> None:
    service, _ = _service()
    created = service.create_preset(_draft())
    updated = service.update_preset(created.id, FilterPresetPatch(name="new-name"))
    assert updated.name == "new-name"
    assert updated.payload == {"remoteOnly": True}


def test_update_scope_revalidates_payload() -> None:
    service, _ = _service()
    created = service.create_preset(_draft())
    with pytest.raises(DomainValidationError, match="not valid for scope"):
        service.update_preset(
            created.id,
            FilterPresetPatch(scope=FilterPresetScope.APPLICATIONS),
        )


def test_update_payload_only_validated_against_existing_scope() -> None:
    service, _ = _service()
    created = service.create_preset(_draft())
    updated = service.update_preset(created.id, FilterPresetPatch(payload={"level": "senior"}))
    assert updated.payload == {"level": "senior"}
    with pytest.raises(DomainValidationError, match="not valid for scope"):
        service.update_preset(created.id, FilterPresetPatch(payload={"status": "applied"}))


def test_update_missing_raises() -> None:
    service, _ = _service()
    with pytest.raises(FilterPresetNotFoundError):
        service.update_preset(FilterPresetId(999), FilterPresetPatch(name="x"))


def test_delete() -> None:
    service, _ = _service()
    created = service.create_preset(_draft())
    service.delete_preset(created.id)
    with pytest.raises(FilterPresetNotFoundError):
        service.get_preset(created.id)


def test_delete_missing_raises() -> None:
    service, _ = _service()
    with pytest.raises(FilterPresetNotFoundError):
        service.delete_preset(FilterPresetId(999))

"""Domain tests for saved filter presets."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.filter_presets import (
    FilterPresetDraft,
    FilterPresetPatch,
    FilterPresetScope,
)
from job_tracker_api.domain.validation import DomainValidationError


def test_draft_accepts_valid_payload() -> None:
    draft = FilterPresetDraft(
        name="  Remote backend  ",
        scope=FilterPresetScope.JOBS,
        payload={"remoteOnly": True, "level": "senior", "tag": ["remote"]},
    )
    assert draft.name == "Remote backend"
    assert draft.scope is FilterPresetScope.JOBS
    assert draft.payload["remoteOnly"] is True


def test_draft_rejects_unknown_key() -> None:
    with pytest.raises(DomainValidationError, match="not valid for scope"):
        FilterPresetDraft(name="x", scope=FilterPresetScope.JOBS, payload={"bogus": "y"})


def test_draft_rejects_applications_key_on_jobs_scope() -> None:
    with pytest.raises(DomainValidationError):
        FilterPresetDraft(
            name="x",
            scope=FilterPresetScope.JOBS,
            payload={"status": "applied"},
        )


def test_draft_accepts_applications_keys() -> None:
    draft = FilterPresetDraft(
        name="pipeline",
        scope=FilterPresetScope.APPLICATIONS,
        payload={"status": "interview", "followUp": True, "jobId": 7},
    )
    assert draft.scope is FilterPresetScope.APPLICATIONS


def test_draft_rejects_float_values() -> None:
    with pytest.raises(DomainValidationError, match="string, number, boolean"):
        FilterPresetDraft(name="x", scope=FilterPresetScope.JOBS, payload={"maxAgeDays": 1.5})


def test_draft_rejects_non_string_list_items() -> None:
    with pytest.raises(DomainValidationError, match="only strings"):
        FilterPresetDraft(
            name="x",
            scope=FilterPresetScope.JOBS,
            payload={"tag": ["ok", 3]},
        )


def test_draft_rejects_too_many_keys() -> None:
    payload: dict[str, object] = {f"k{i}": "v" for i in range(21)}
    with pytest.raises(DomainValidationError, match="at most 20 keys"):
        FilterPresetDraft(name="x", scope=FilterPresetScope.JOBS, payload=payload)


def test_patch_payload_without_scope_defers_to_service() -> None:
    patch = FilterPresetPatch(payload={"status": "applied"})
    assert patch.payload == {"status": "applied"}
    assert patch.scope is None


def test_patch_validates_payload_against_new_scope() -> None:
    with pytest.raises(DomainValidationError):
        FilterPresetPatch(scope=FilterPresetScope.APPLICATIONS, payload={"remoteOnly": True})


def test_patch_name_only_is_valid() -> None:
    patch = FilterPresetPatch(name="renamed")
    assert patch.name == "renamed"
    assert patch.scope is None
    assert patch.payload is None

"""TouchpointPatch domain invariant tests."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from job_tracker_api.domain import validation as val
from job_tracker_api.domain.touchpoint_patch import TouchpointPatch

AT = datetime(2026, 1, 10, 14, 0, tzinfo=UTC)


class TestTouchpointPatch:
    def test_clear_flag_conflicts_rejected(self) -> None:
        with pytest.raises(val.DomainValidationError):
            TouchpointPatch(clear_company=True, company="Acme")
        with pytest.raises(val.DomainValidationError):
            TouchpointPatch(clear_occurred_at=True, occurred_at=AT)
        with pytest.raises(val.DomainValidationError):
            TouchpointPatch(clear_contact_id=True, contact_id=val.ContactId(1))

    def test_clear_flags_allowed_alone(self) -> None:
        patch = TouchpointPatch(
            clear_channel=True,
            clear_outcome=True,
            clear_salary_currency=True,
            clear_transcript=True,
        )
        assert patch.clear_channel
        assert patch.clear_transcript

    def test_setting_bound_while_clearing_currency_rejected(self) -> None:
        with pytest.raises(val.DomainValidationError):
            TouchpointPatch(salary_min=5, clear_salary_currency=True)

    def test_partial_salary_patch_is_allowed(self) -> None:
        # currency may already exist on the stored row — service validates merge.
        patch = TouchpointPatch(salary_min=50_000)
        assert patch.salary_min == 50_000

    def test_occurred_at_must_be_aware(self) -> None:
        with pytest.raises(val.DomainValidationError):
            TouchpointPatch(occurred_at=datetime(2026, 1, 10))  # noqa: DTZ001

    def test_occurred_on_patchable(self) -> None:
        patch = TouchpointPatch(occurred_on=date(2026, 2, 1))
        assert patch.occurred_on == date(2026, 2, 1)

    def test_tags_patch_normalized(self) -> None:
        patch = TouchpointPatch(tags=("Go", "go"))
        assert patch.tags == ("go",)

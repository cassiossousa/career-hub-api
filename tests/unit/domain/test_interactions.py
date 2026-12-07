"""Interaction domain invariant tests."""

from __future__ import annotations

import dataclasses
from datetime import UTC, date, datetime

import pytest

from job_tracker_api.domain import interactions as ia
from job_tracker_api.domain import validation as val

ON = date(2026, 1, 10)
AT = datetime(2026, 1, 10, 14, 0, tzinfo=UTC)


def _base_entity() -> ia.Interaction:
    return ia.Interaction(
        id=val.InteractionId(1),
        occurred_on=ON,
        kind=ia.InteractionKind.INTERVIEW,
        occurred_at=AT,
        channel=ia.InteractionChannel.VIDEO,
        outcome=None,
        contact_id=None,
        application_id=None,
        company="Acme",
        role="Backend Engineer",
        salary_min=None,
        salary_max=None,
        salary_currency=None,
        resume_kind=None,
        resume_ref=None,
        resume_id=None,
        notes=None,
        transcript=None,
        tags=(),
        created_at=AT,
        updated_at=AT,
    )


class TestInteractionDraft:
    def test_defaults(self) -> None:
        draft = ia.InteractionDraft(occurred_on=ON)
        assert draft.kind is ia.InteractionKind.CONVERSATION
        assert draft.occurred_at is None
        assert draft.channel is None
        assert draft.outcome is None
        assert draft.tags == ()

    def test_occurred_at_must_be_aware(self) -> None:
        with pytest.raises(val.DomainValidationError):
            ia.InteractionDraft(
                occurred_on=ON,
                occurred_at=datetime(2026, 1, 10, 14, 0),  # noqa: DTZ001
            )

    def test_accepts_aware_occurred_at(self) -> None:
        draft = ia.InteractionDraft(occurred_on=ON, occurred_at=AT)
        assert draft.occurred_at == AT

    def test_kind_defaults(self) -> None:
        draft = ia.InteractionDraft(occurred_on=ON, kind=ia.InteractionKind.INTERVIEW)
        assert draft.kind is ia.InteractionKind.INTERVIEW
        with pytest.raises(ValueError, match="not a valid"):
            ia.InteractionKind("bogus")

    def test_optional_enums_stay_none(self) -> None:
        draft = ia.InteractionDraft(occurred_on=ON)
        assert draft.channel is None
        assert draft.outcome is None
        assert draft.resume_kind is None

    def test_salary_requires_currency(self) -> None:
        with pytest.raises(val.DomainValidationError, match="salary_currency"):
            ia.InteractionDraft(occurred_on=ON, salary_min=100_000)
        with pytest.raises(val.DomainValidationError, match="salary_currency"):
            ia.InteractionDraft(occurred_on=ON, salary_max=120_000)

    def test_salary_valid_with_currency(self) -> None:
        draft = ia.InteractionDraft(
            occurred_on=ON,
            salary_min=100_000,
            salary_max=120_000,
            salary_currency="brl",
        )
        assert draft.salary_currency == "BRL"
        assert draft.salary_min == 100_000

    def test_salary_order_and_bounds(self) -> None:
        with pytest.raises(val.DomainValidationError, match="must not exceed"):
            ia.InteractionDraft(
                occurred_on=ON, salary_min=200_000, salary_max=100_000, salary_currency="BRL"
            )
        with pytest.raises(val.DomainValidationError, match="non-negative"):
            ia.InteractionDraft(occurred_on=ON, salary_min=-5, salary_currency="BRL")
        with pytest.raises(val.DomainValidationError, match="3-letter"):
            ia.InteractionDraft(occurred_on=ON, salary_min=1, salary_currency="US")

    def test_currency_alone_is_allowed(self) -> None:
        draft = ia.InteractionDraft(occurred_on=ON, salary_currency="USD")
        assert draft.salary_currency == "USD"

    def test_text_fields_cleaned_and_bounded(self) -> None:
        draft = ia.InteractionDraft(occurred_on=ON, company="  Acme  ", role=" ")
        assert draft.company == "Acme"
        assert draft.role is None
        with pytest.raises(val.DomainValidationError, match="at most"):
            ia.InteractionDraft(occurred_on=ON, notes="x" * 2001)
        with pytest.raises(val.DomainValidationError, match="at most"):
            ia.InteractionDraft(occurred_on=ON, transcript="x" * 40_001)
        assert ia.InteractionDraft(occurred_on=ON, transcript="x" * 40_000).transcript

    def test_tags_normalized(self) -> None:
        draft = ia.InteractionDraft(occurred_on=ON, tags=("Backend", "python", "BACKEND"))
        assert draft.tags == ("backend", "python")


class TestInteractionPatch:
    def test_clear_flag_conflicts_rejected(self) -> None:
        with pytest.raises(val.DomainValidationError):
            ia.InteractionPatch(clear_company=True, company="Acme")
        with pytest.raises(val.DomainValidationError):
            ia.InteractionPatch(clear_occurred_at=True, occurred_at=AT)
        with pytest.raises(val.DomainValidationError):
            ia.InteractionPatch(clear_contact_id=True, contact_id=val.ContactId(1))

    def test_clear_flags_allowed_alone(self) -> None:
        patch = ia.InteractionPatch(
            clear_channel=True,
            clear_outcome=True,
            clear_salary_currency=True,
            clear_transcript=True,
        )
        assert patch.clear_channel
        assert patch.clear_transcript

    def test_setting_bound_while_clearing_currency_rejected(self) -> None:
        with pytest.raises(val.DomainValidationError):
            ia.InteractionPatch(salary_min=5, clear_salary_currency=True)

    def test_partial_salary_patch_is_allowed(self) -> None:
        # currency may already exist on the stored row — service validates merge.
        patch = ia.InteractionPatch(salary_min=50_000)
        assert patch.salary_min == 50_000

    def test_occurred_at_must_be_aware(self) -> None:
        with pytest.raises(val.DomainValidationError):
            ia.InteractionPatch(occurred_at=datetime(2026, 1, 10))  # noqa: DTZ001

    def test_occurred_on_patchable(self) -> None:
        patch = ia.InteractionPatch(occurred_on=date(2026, 2, 1))
        assert patch.occurred_on == date(2026, 2, 1)

    def test_tags_patch_normalized(self) -> None:
        patch = ia.InteractionPatch(tags=("Go", "go"))
        assert patch.tags == ("go",)


class TestInteractionEntity:
    def test_roundtrip_shape(self) -> None:
        entity = dataclasses.replace(_base_entity(), salary_min=90_000, salary_currency="BRL")
        assert entity.id == val.InteractionId(1)
        assert entity.salary_currency == "BRL"

    def test_entity_validates_salary_currency_rule(self) -> None:
        with pytest.raises(val.DomainValidationError, match="salary_currency"):
            dataclasses.replace(_base_entity(), salary_max=80_000)

    def test_entity_requires_aware_timestamps(self) -> None:
        with pytest.raises(val.DomainValidationError):
            dataclasses.replace(_base_entity(), updated_at=datetime(2026, 1, 1))  # noqa: DTZ001


class TestInteractionQuery:
    def test_defaults(self) -> None:
        query = ia.InteractionQuery()
        assert query.sort is ia.InteractionSort.OCCURRED_DESC
        assert query.limit == 50
        assert query.offset == 0

    def test_date_range_order_enforced(self) -> None:
        with pytest.raises(val.DomainValidationError, match="occurred_from"):
            ia.InteractionQuery(occurred_from=date(2026, 2, 1), occurred_to=date(2026, 1, 1))

    def test_q_bounded(self) -> None:
        with pytest.raises(val.DomainValidationError, match="at most"):
            ia.InteractionQuery(q="x" * 201)
        assert ia.InteractionQuery(q="  acme ").q == "acme"

    def test_sort_ascending(self) -> None:
        query = ia.InteractionQuery(sort=ia.InteractionSort.OCCURRED_ASC)
        assert query.sort is ia.InteractionSort.OCCURRED_ASC

"""Touchpoint domain invariant tests."""

from __future__ import annotations

import dataclasses
from datetime import UTC, date, datetime

import pytest

from job_tracker_api.domain import touchpoints as ia
from job_tracker_api.domain import validation as val

ON = date(2026, 1, 10)
AT = datetime(2026, 1, 10, 14, 0, tzinfo=UTC)


def _base_entity() -> ia.Touchpoint:
    return ia.Touchpoint(
        id=val.TouchpointId(1),
        occurred_on=ON,
        kind=ia.TouchpointKind.INTERVIEW,
        occurred_at=AT,
        channel=ia.TouchpointChannel.VIDEO,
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


class TestTouchpointDraft:
    def test_defaults(self) -> None:
        draft = ia.TouchpointDraft(occurred_on=ON)
        assert draft.kind is ia.TouchpointKind.CONVERSATION
        assert draft.occurred_at is None
        assert draft.channel is None
        assert draft.outcome is None
        assert draft.tags == ()

    def test_occurred_at_must_be_aware(self) -> None:
        with pytest.raises(val.DomainValidationError):
            ia.TouchpointDraft(
                occurred_on=ON,
                occurred_at=datetime(2026, 1, 10, 14, 0),  # noqa: DTZ001
            )

    def test_accepts_aware_occurred_at(self) -> None:
        draft = ia.TouchpointDraft(occurred_on=ON, occurred_at=AT)
        assert draft.occurred_at == AT

    def test_kind_defaults(self) -> None:
        draft = ia.TouchpointDraft(occurred_on=ON, kind=ia.TouchpointKind.INTERVIEW)
        assert draft.kind is ia.TouchpointKind.INTERVIEW
        with pytest.raises(ValueError, match="not a valid"):
            ia.TouchpointKind("bogus")

    def test_optional_enums_stay_none(self) -> None:
        draft = ia.TouchpointDraft(occurred_on=ON)
        assert draft.channel is None
        assert draft.outcome is None
        assert draft.resume_kind is None

    def test_coerce_opt_enum_accepts_strings_and_members(self) -> None:
        assert val.coerce_opt_enum("interview", ia.TouchpointKind) is ia.TouchpointKind.INTERVIEW
        assert val.coerce_opt_enum(ia.TouchpointKind.INTERVIEW, ia.TouchpointKind) is (
            ia.TouchpointKind.INTERVIEW
        )
        assert val.coerce_opt_enum(None, ia.TouchpointKind) is None

    def test_salary_requires_currency(self) -> None:
        with pytest.raises(val.DomainValidationError, match="salary_currency"):
            ia.TouchpointDraft(occurred_on=ON, salary_min=100_000)
        with pytest.raises(val.DomainValidationError, match="salary_currency"):
            ia.TouchpointDraft(occurred_on=ON, salary_max=120_000)

    def test_salary_valid_with_currency(self) -> None:
        draft = ia.TouchpointDraft(
            occurred_on=ON,
            salary_min=100_000,
            salary_max=120_000,
            salary_currency="brl",
        )
        assert draft.salary_currency == "BRL"
        assert draft.salary_min == 100_000

    def test_salary_order_and_bounds(self) -> None:
        with pytest.raises(val.DomainValidationError, match="must not exceed"):
            ia.TouchpointDraft(
                occurred_on=ON, salary_min=200_000, salary_max=100_000, salary_currency="BRL"
            )
        with pytest.raises(val.DomainValidationError, match="non-negative"):
            ia.TouchpointDraft(occurred_on=ON, salary_min=-5, salary_currency="BRL")
        with pytest.raises(val.DomainValidationError, match="3-letter"):
            ia.TouchpointDraft(occurred_on=ON, salary_min=1, salary_currency="US")

    def test_currency_alone_is_allowed(self) -> None:
        draft = ia.TouchpointDraft(occurred_on=ON, salary_currency="USD")
        assert draft.salary_currency == "USD"

    def test_text_fields_cleaned_and_bounded(self) -> None:
        draft = ia.TouchpointDraft(occurred_on=ON, company="  Acme  ", role=" ")
        assert draft.company == "Acme"
        assert draft.role is None
        with pytest.raises(val.DomainValidationError, match="at most"):
            ia.TouchpointDraft(occurred_on=ON, notes="x" * 2001)
        with pytest.raises(val.DomainValidationError, match="at most"):
            ia.TouchpointDraft(occurred_on=ON, transcript="x" * 40_001)
        assert ia.TouchpointDraft(occurred_on=ON, transcript="x" * 40_000).transcript

    def test_tags_normalized(self) -> None:
        draft = ia.TouchpointDraft(occurred_on=ON, tags=("Backend", "python", "BACKEND"))
        assert draft.tags == ("backend", "python")

    def test_each_text_field_bounded_independently(self) -> None:
        with pytest.raises(val.DomainValidationError, match="company"):
            ia.TouchpointDraft(occurred_on=ON, company="c" * 201)
        with pytest.raises(val.DomainValidationError, match="role"):
            ia.TouchpointDraft(occurred_on=ON, role="r" * 201)
        with pytest.raises(val.DomainValidationError, match="resume_ref"):
            ia.TouchpointDraft(occurred_on=ON, resume_ref="r" * 501)
        ok = ia.TouchpointDraft(
            occurred_on=ON,
            company="c" * 200,
            role="r" * 200,
            resume_ref="r" * 500,
        )
        assert ok.company == "c" * 200
        assert ok.resume_ref == "r" * 500

    def test_all_text_fields_cleaned_to_their_own_attribute(self) -> None:
        draft = ia.TouchpointDraft(
            occurred_on=ON,
            company="  Acme  ",
            role="  Eng  ",
            resume_ref="  ref-1  ",
            notes="  note  ",
            transcript="  tr  ",
        )
        assert draft.company == "Acme"
        assert draft.role == "Eng"
        assert draft.resume_ref == "ref-1"
        assert draft.notes == "note"
        assert draft.transcript == "tr"

    def test_blank_text_fields_become_none(self) -> None:
        draft = ia.TouchpointDraft(occurred_on=ON, company="   ", resume_ref="\t", notes="")
        assert draft.company is None
        assert draft.resume_ref is None
        assert draft.notes is None


class TestTouchpointEntity:
    def test_roundtrip_shape(self) -> None:
        entity = dataclasses.replace(_base_entity(), salary_min=90_000, salary_currency="BRL")
        assert entity.id == val.TouchpointId(1)
        assert entity.salary_currency == "BRL"

    def test_entity_validates_salary_currency_rule(self) -> None:
        with pytest.raises(val.DomainValidationError, match="salary_currency"):
            dataclasses.replace(_base_entity(), salary_max=80_000)

    def test_entity_requires_aware_timestamps(self) -> None:
        naive = datetime(2026, 1, 1)  # noqa: DTZ001 — intentionally naive for the test
        with pytest.raises(val.DomainValidationError):
            dataclasses.replace(_base_entity(), updated_at=naive)
        with pytest.raises(val.DomainValidationError):
            dataclasses.replace(_base_entity(), created_at=naive)
        with pytest.raises(val.DomainValidationError):
            dataclasses.replace(_base_entity(), occurred_at=naive)

    def test_entity_rejects_inverted_and_negative_salary(self) -> None:
        with pytest.raises(val.DomainValidationError):
            dataclasses.replace(
                _base_entity(), salary_min=200_000, salary_max=100_000, salary_currency="BRL"
            )
        with pytest.raises(val.DomainValidationError):
            dataclasses.replace(_base_entity(), salary_min=-1, salary_currency="BRL")

    def test_entity_rejects_empty_currency_with_bounds(self) -> None:
        with pytest.raises(val.DomainValidationError, match="salary_currency"):
            dataclasses.replace(_base_entity(), salary_min=1, salary_currency="")

    def test_entity_normalizes_tags_and_keeps_enums(self) -> None:
        entity = dataclasses.replace(
            _base_entity(),
            outcome=ia.TouchpointOutcome.POSITIVE,
            resume_kind=ia.ResumeKind.TAILORED,
            tags=("Go", "go", "Rust"),
        )
        assert entity.outcome is ia.TouchpointOutcome.POSITIVE
        assert entity.resume_kind is ia.ResumeKind.TAILORED
        assert entity.tags == ("go", "rust")

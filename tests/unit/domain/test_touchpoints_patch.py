"""TouchpointPatch domain invariant tests."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime

import pytest

from job_tracker_api.domain import validation as val
from job_tracker_api.domain.touchpoints import (
    ResumeKind,
    TouchpointChannel,
    TouchpointOutcome,
    TouchpointPatch,
)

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
        with pytest.raises(val.DomainValidationError):
            TouchpointPatch(salary_max=5, clear_salary_currency=True)
        with pytest.raises(val.DomainValidationError):
            TouchpointPatch(salary_min=5, salary_currency="BRL", clear_salary_currency=True)

    def test_clearing_currency_without_bounds_is_allowed(self) -> None:
        patch = TouchpointPatch(clear_salary_currency=True)
        assert patch.clear_salary_currency

    def test_inverted_salary_bounds_rejected(self) -> None:
        with pytest.raises(val.DomainValidationError):
            TouchpointPatch(salary_min=200, salary_max=100)
        with pytest.raises(val.DomainValidationError):
            TouchpointPatch(salary_min=-1)

    def test_invalid_currency_rejected(self) -> None:
        with pytest.raises(val.DomainValidationError):
            TouchpointPatch(salary_currency="US")
        assert TouchpointPatch(salary_currency="brl").salary_currency == "BRL"

    def test_occurred_at_patch_must_be_aware(self) -> None:
        with pytest.raises(val.DomainValidationError):
            TouchpointPatch(occurred_at=datetime(2026, 1, 10, tzinfo=UTC).replace(tzinfo=None))

    def test_patch_text_fields_cleaned(self) -> None:
        patch = TouchpointPatch(company="  Acme  ", notes="  hi  ")
        assert patch.company == "Acme"
        assert patch.notes == "hi"
        with pytest.raises(val.DomainValidationError):
            TouchpointPatch(resume_ref="r" * 501)

    def test_partial_salary_patch_is_allowed(self) -> None:
        # currency may already exist on the stored row — service validates merge.
        patch = TouchpointPatch(salary_min=50_000)
        assert patch.salary_min == 50_000

    def test_occurred_at_must_be_aware(self) -> None:
        with pytest.raises(val.DomainValidationError):
            TouchpointPatch(occurred_at=datetime(2026, 1, 10, tzinfo=UTC).replace(tzinfo=None))

    def test_occurred_on_patchable(self) -> None:
        patch = TouchpointPatch(occurred_on=date(2026, 2, 1))
        assert patch.occurred_on == date(2026, 2, 1)

    def test_tags_patch_normalized(self) -> None:
        patch = TouchpointPatch(tags=("Go", "go"))
        assert patch.tags == ("go",)


def _conflicts() -> list[tuple[str, Callable[[], TouchpointPatch]]]:
    return [
        ("occurred_at", lambda: TouchpointPatch(clear_occurred_at=True, occurred_at=AT)),
        ("channel", lambda: TouchpointPatch(clear_channel=True, channel=TouchpointChannel.PHONE)),
        (
            "outcome",
            lambda: TouchpointPatch(clear_outcome=True, outcome=TouchpointOutcome.POSITIVE),
        ),
        ("contact_id", lambda: TouchpointPatch(clear_contact_id=True, contact_id=val.ContactId(1))),
        (
            "application_id",
            lambda: TouchpointPatch(clear_application_id=True, application_id=val.ApplicationId(1)),
        ),
        ("company", lambda: TouchpointPatch(clear_company=True, company="Acme")),
        ("role", lambda: TouchpointPatch(clear_role=True, role="Eng")),
        ("salary_min", lambda: TouchpointPatch(clear_salary_min=True, salary_min=1)),
        ("salary_max", lambda: TouchpointPatch(clear_salary_max=True, salary_max=1)),
        (
            "salary_currency",
            lambda: TouchpointPatch(clear_salary_currency=True, salary_currency="BRL"),
        ),
        (
            "resume_kind",
            lambda: TouchpointPatch(clear_resume_kind=True, resume_kind=ResumeKind.PORTFOLIO),
        ),
        ("resume_ref", lambda: TouchpointPatch(clear_resume_ref=True, resume_ref="ref")),
        ("resume_id", lambda: TouchpointPatch(clear_resume_id=True, resume_id=val.ResumeId(1))),
        ("notes", lambda: TouchpointPatch(clear_notes=True, notes="n")),
        ("transcript", lambda: TouchpointPatch(clear_transcript=True, transcript="t")),
    ]


@pytest.mark.parametrize(("field_name", "make"), _conflicts())
def test_every_clear_flag_conflicts_with_its_value(
    field_name: str, make: Callable[[], TouchpointPatch]
) -> None:
    with pytest.raises(
        val.DomainValidationError,
        match=rf"clear_{field_name} cannot be combined with {field_name}",
    ):
        make()

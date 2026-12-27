"""Word-boundary slot-matcher regression tests.

``_match_slot`` consumes ``_field_text_and_starts`` output; a pattern must
begin on a normalized word boundary (it may end mid-word so ``sex`` still
resolves ``sexo``). These tests pin the ``city``-inside-``ethnicity``
collision that used to hijack EEO fields into the ``location`` slot.
"""

from __future__ import annotations

from job_tracker_api.domain.apply_answers import _field_text_and_starts, _match_slot
from job_tracker_api.domain.apply_forms import ApplyFormField


def _slot_for(field: ApplyFormField) -> str | None:
    text, starts = _field_text_and_starts(field)
    return _match_slot(text, starts)


class TestWordBoundaryMatching:
    def test_city_inside_ethnicity_does_not_claim_location(self) -> None:
        field = ApplyFormField(
            key="hispanic_ethnicity",
            label="Hispanic or Latino ethnicity",
        )
        assert _slot_for(field) == "ethnicity"

    def test_phone_inside_microphone_does_not_claim_phone(self) -> None:
        field = ApplyFormField(key="microphone", label="Microphone")
        assert _slot_for(field) is None

    def test_city_inside_capacity_does_not_claim_location(self) -> None:
        field = ApplyFormField(key="capacity", label="Capacity")
        assert _slot_for(field) is None

    def test_plain_city_still_claims_location(self) -> None:
        field = ApplyFormField(key="candidate-location", label="Location (City)")
        assert _slot_for(field) == "location"

    def test_word_prefix_forms_still_match(self) -> None:
        # ``sex`` may end mid-word so pt-BR "Sexo" resolves.
        assert _slot_for(ApplyFormField(key="sexo", label="Sexo")) == "sex_at_birth"
        # ``email`` resolves plural/prefixed forms.
        assert _slot_for(ApplyFormField(key="emails", label="Emails")) == "email"

    def test_phone_inside_saxophone_does_not_match(self) -> None:
        field = ApplyFormField(key="saxophone", label="Saxophone")
        assert _slot_for(field) is None


class TestSolidesFieldKeys:
    """Sólides wizard keys are ``about.<camelCase>`` prop names; the label
    is often just a placeholder, so the machine key must resolve the slot."""

    def test_birthday_key_resolves_birth_date(self) -> None:
        field = ApplyFormField(key="about.birthday", label="Ex: dd/mm/aaaa")
        assert _slot_for(field) == "birth_date"

    def test_is_disabled_person_key_resolves_disability(self) -> None:
        field = ApplyFormField(key="about.isDisabledPerson", label="Selecione")
        assert _slot_for(field) == "disability_status"

    def test_pcd_label_resolves_disability(self) -> None:
        field = ApplyFormField(key="pcd", label="Possui PCD?", section="")
        assert _slot_for(field) == "disability_status"

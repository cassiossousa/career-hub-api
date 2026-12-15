"""LLM-candidate selection and slot-value resolution for apply answers."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.apply_answers import llm_candidate_fields
from job_tracker_api.domain.apply_forms import ApplyFormField, ApplyFormFieldKind
from job_tracker_api.domain.apply_slot_values import slot_values

from .apply_answers_fixtures import _basics, _fact


class TestLlmCandidates:
    def test_free_text_unanswered_is_candidate(self) -> None:
        fields = (
            ApplyFormField(key="essay", label="Why do you want to work here?"),
            ApplyFormField(key="email", label="Email"),
        )
        candidates = llm_candidate_fields(fields, {"email"})
        assert [f.key for f in candidates] == ["essay"]

    def test_slot_matched_field_never_candidate(self) -> None:
        """Canonical questions stay fact-or-blank even when unanswered."""
        fields = (
            ApplyFormField(key="salary", label="Salary expectation"),
            ApplyFormField(key="auth", label="Authorized to work in the US?"),
        )
        assert llm_candidate_fields(fields, set()) == ()

    def test_non_text_kinds_excluded(self) -> None:
        fields = (
            ApplyFormField(key="s", label="Pick one", kind=ApplyFormFieldKind.SELECT),
            ApplyFormField(key="b", label="Yes or no", kind=ApplyFormFieldKind.BOOLEAN),
            ApplyFormField(key="f", label="Upload", kind=ApplyFormFieldKind.FILE),
            ApplyFormField(key="t", label="Notes"),
        )
        candidates = llm_candidate_fields(fields, set())
        assert [f.key for f in candidates] == ["t"]

    def test_candidate_cap(self) -> None:
        fields = tuple(ApplyFormField(key=f"q{i}", label=f"Question {i}") for i in range(30))
        assert len(llm_candidate_fields(fields, set())) == 20


class TestSlotValues:
    def test_facts_win_over_basics(self) -> None:
        values = slot_values(
            facts=[_fact("email", "fact@example.com")],
            basics=_basics(),
        )
        assert values["email"] == "fact@example.com"

    def test_builtin_slots_from_basics(self) -> None:
        values = slot_values(facts=[], basics=_basics())
        assert values["first_name"] == "Ada"
        assert values["last_name"] == "Lovelace"
        assert values["full_name"] == "Ada Lovelace"
        assert values["location"] == "London"
        assert values["linkedin"] == "https://linkedin.com/in/ada"
        assert values["email"] == "ada@example.com"

    def test_pronouns_slot_from_basics(self) -> None:
        basics = replace(_basics(), pronouns="elu/delu")
        values = slot_values(facts=[], basics=basics)
        assert values["pronouns"] == "elu/delu"

    def test_unresolvable_slots_absent(self) -> None:
        values = slot_values(facts=[], basics=None)
        assert values == {}

    def test_fact_only_slots_present_without_basics(self) -> None:
        values = slot_values(
            facts=[_fact("work_authorization", "Yes")],
            basics=None,
        )
        assert values == {"work_authorization": "Yes"}

    def test_salary_expectation_injected_when_slot_unclaimed(self) -> None:
        values = slot_values(facts=[], basics=None, salary_expectation="12000")
        assert values == {"salary_expectation": "12000"}

    def test_salary_expectation_fact_wins_over_injected(self) -> None:
        values = slot_values(
            facts=[_fact("salary_expectation", "15000")],
            basics=None,
            salary_expectation="12000",
        )
        assert values["salary_expectation"] == "15000"

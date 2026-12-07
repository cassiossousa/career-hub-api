"""Unit tests for deterministic apply-answer resolution."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from job_tracker_api.domain.apply_answers import (
    AnswerContext,
    llm_candidate_fields,
    resolve_answers,
    slot_values,
)
from job_tracker_api.domain.apply_artifacts import (
    COVER_LETTER_FILENAME,
    RESUME_FILENAME,
)
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    ProposedAnswer,
)
from job_tracker_api.domain.portfolio_content import (
    PortfolioBasics,
    PortfolioLink,
    PortfolioLinkKind,
)
from job_tracker_api.domain.profile_facts import (
    FactCategory,
    FactSensitivity,
    ProfileFact,
)
from tests.support.fakes.builders import NOW


def _fact(key: str, value: str = "fact-value") -> ProfileFact:
    return ProfileFact(
        id=1,
        key=key,
        category=FactCategory.WORK_AUTHORIZATION,
        value=value,
        sensitivity=FactSensitivity.NORMAL,
        created_at=NOW,
        updated_at=NOW,
    )


def _basics() -> PortfolioBasics:
    return PortfolioBasics(
        full_name="Ada Lovelace",
        location="London",
        links=(
            PortfolioLink(kind=PortfolioLinkKind.LINKEDIN, url="https://linkedin.com/in/ada"),
            PortfolioLink(kind=PortfolioLinkKind.EMAIL, url="mailto:ada@example.com"),
        ),
    )


def _resolve(
    fields: Sequence[ApplyFormField],
    *,
    facts: Sequence[ProfileFact],
    basics: PortfolioBasics,
    **flags: bool,
) -> dict[str, ProposedAnswer]:
    return resolve_answers(
        fields,
        context=AnswerContext(
            facts=facts,
            basics=basics,
            has_resume=flags["has_resume"],
            has_cover_letter=flags["has_cover_letter"],
        ),
    )


def _resolve_with_salary(
    fields: Sequence[ApplyFormField],
    *,
    facts: Sequence[ProfileFact],
    basics: PortfolioBasics,
    salary_expectation: ProposedAnswer,
) -> dict[str, ProposedAnswer]:
    return resolve_answers(
        fields,
        context=AnswerContext(
            facts=facts,
            basics=basics,
            has_resume=True,
            has_cover_letter=False,
            salary_expectation=salary_expectation,
        ),
    )


class TestResolveAnswers:
    def test_fact_substring_match(self) -> None:
        fields = (ApplyFormField(key="q1", label="Are you authorized to work in the US?"),)
        answers = _resolve(
            fields,
            facts=[_fact("work_authorization", "Yes")],
            basics=_basics(),
            has_resume=True,
            has_cover_letter=False,
        )
        # "workauthorization" is not a substring of the normalized label, so
        # the slot alias path resolves it instead.
        assert answers["q1"].value == "Yes"
        assert answers["q1"].source is ApplyAnswerSource.FACT

    def test_name_fields_from_basics(self) -> None:
        fields = (
            ApplyFormField(key="first_name", label="First Name"),
            ApplyFormField(key="last_name", label="Last Name"),
        )
        answers = _resolve(
            fields,
            facts=[],
            basics=_basics(),
            has_resume=True,
            has_cover_letter=False,
        )
        assert answers["first_name"].value == "Ada"
        assert answers["last_name"].value == "Lovelace"
        assert answers["first_name"].source is ApplyAnswerSource.RESUME

    def test_email_link_strips_mailto(self) -> None:
        fields = (ApplyFormField(key="email", label="Email"),)
        answers = _resolve(
            fields, facts=[], basics=_basics(), has_resume=True, has_cover_letter=False
        )
        assert answers["email"].value == "ada@example.com"

    def test_unmatched_field_absent(self) -> None:
        fields = (ApplyFormField(key="essay", label="Why do you want to work here?"),)
        answers = _resolve(
            fields, facts=[], basics=_basics(), has_resume=True, has_cover_letter=False
        )
        assert answers == {}

    def test_file_fields_map_to_attachments(self) -> None:
        fields = (
            ApplyFormField(key="resume", label="Resume", kind=ApplyFormFieldKind.FILE),
            ApplyFormField(key="cover", label="Cover letter", kind=ApplyFormFieldKind.FILE),
        )
        answers = _resolve(
            fields,
            facts=[],
            basics=_basics(),
            has_resume=True,
            has_cover_letter=True,
        )
        assert answers["resume"].value == RESUME_FILENAME
        assert answers["cover"].value == COVER_LETTER_FILENAME

    def test_file_field_without_document_stays_empty(self) -> None:
        fields = (ApplyFormField(key="resume", label="Resume", kind=ApplyFormFieldKind.FILE),)
        answers = _resolve(
            fields, facts=[], basics=_basics(), has_resume=False, has_cover_letter=False
        )
        assert answers == {}

    def test_company_name_not_full_name(self) -> None:
        fields = (ApplyFormField(key="company", label="Company name"),)
        answers = _resolve(
            fields, facts=[], basics=_basics(), has_resume=True, has_cover_letter=False
        )
        assert answers == {}

    def test_salary_expectation_uses_context_proposal(self) -> None:
        fields = (ApplyFormField(key="salary", label="Salary expectation"),)
        answers = _resolve_with_salary(
            fields,
            facts=[],
            basics=_basics(),
            salary_expectation=ProposedAnswer("12000", ApplyAnswerSource.JOB, 0.95),
        )
        assert answers["salary"].value == "12000"
        assert answers["salary"].source is ApplyAnswerSource.JOB

    def test_salary_fact_wins_over_context_proposal(self) -> None:
        fields = (ApplyFormField(key="salary", label="Salary expectation"),)
        answers = _resolve_with_salary(
            fields,
            facts=[_fact("salary_expectation", "15000")],
            basics=_basics(),
            salary_expectation=ProposedAnswer("12000", ApplyAnswerSource.JOB, 0.95),
        )
        assert answers["salary"].value == "15000"
        assert answers["salary"].source is ApplyAnswerSource.FACT

    def test_salary_without_proposal_stays_unanswered(self) -> None:
        fields = (ApplyFormField(key="salary", label="Salary expectation"),)
        answers = _resolve(
            fields, facts=[], basics=_basics(), has_resume=True, has_cover_letter=False
        )
        assert answers == {}


class TestSlotBoundaries:
    """End-to-end check that word-boundary matching reaches resolution."""

    def test_ethnicity_does_not_claim_location(self) -> None:
        # "city" inside "ethnicity" must not hijack the location slot.
        fields = (ApplyFormField(key="hispanic_ethnicity", label="Ethnicity"),)
        answers = _resolve(
            fields,
            facts=[_fact("ethnicity", "Parda")],
            basics=_basics(),
            has_resume=True,
            has_cover_letter=False,
        )
        assert answers["hispanic_ethnicity"].value == "Parda"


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

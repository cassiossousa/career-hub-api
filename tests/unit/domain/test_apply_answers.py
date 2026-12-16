"""Unit tests for deterministic apply-answer resolution."""

from __future__ import annotations

from collections.abc import Sequence

from job_tracker_api.domain.apply_answers import (
    AnswerContext,
    propose_cover_letter_uploads,
    resolve_answers,
)
from job_tracker_api.domain.apply_forms import (
    COVER_LETTER_FILENAME,
    RESUME_FILENAME,
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    ProposedAnswer,
)
from job_tracker_api.domain.portfolio_content import PortfolioBasics
from job_tracker_api.domain.profile_facts import ProfileFact

from .apply_answers_fixtures import _basics, _fact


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

    def test_substring_fact_match_reports_confidence(self) -> None:
        fields = (ApplyFormField(key="q1", label="Enter your email address"),)
        answers = _resolve(
            fields,
            facts=[_fact("email", "ada@example.com")],
            basics=_basics(),
            has_resume=True,
            has_cover_letter=False,
        )
        assert answers["q1"].value == "ada@example.com"
        assert answers["q1"].source is ApplyAnswerSource.FACT
        assert answers["q1"].confidence == 0.8

    def test_slot_fact_match_reports_confidence(self) -> None:
        fields = (ApplyFormField(key="salary", label="Salary expectation"),)
        answers = _resolve_with_salary(
            fields,
            facts=[_fact("salary_expectation_usd", "15000")],
            basics=_basics(),
            salary_expectation=ProposedAnswer("12000", ApplyAnswerSource.JOB, 0.95),
        )
        assert answers["salary"].confidence == 0.9

    def test_curriculum_vitae_label_maps_resume_upload(self) -> None:
        fields = (
            ApplyFormField(key="vitae", label="Curriculum Vitae", kind=ApplyFormFieldKind.FILE),
        )
        answers = _resolve(
            fields, facts=[], basics=_basics(), has_resume=True, has_cover_letter=False
        )
        assert answers["vitae"].value == RESUME_FILENAME

    def test_cv_label_maps_resume_upload(self) -> None:
        fields = (ApplyFormField(key="upload", label="Upload CV", kind=ApplyFormFieldKind.FILE),)
        answers = _resolve(
            fields, facts=[], basics=_basics(), has_resume=True, has_cover_letter=False
        )
        assert answers["upload"].value == RESUME_FILENAME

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


class TestProposeCoverLetterUploads:
    def test_only_unanswered_cover_letter_fields_are_proposed(self) -> None:
        fields = (
            ApplyFormField(key="bio", label="Bio", kind=ApplyFormFieldKind.TEXTAREA),
            ApplyFormField(key="cl", label="Cover letter", kind=ApplyFormFieldKind.FILE),
        )
        answers: dict[str, ProposedAnswer] = {}
        propose_cover_letter_uploads(
            fields, answers, source=ApplyAnswerSource.TEMPLATE, confidence=0.6
        )
        assert "bio" not in answers
        assert answers["cl"].value == COVER_LETTER_FILENAME
        assert answers["cl"].source is ApplyAnswerSource.TEMPLATE
        assert answers["cl"].confidence == 0.6

    def test_existing_answer_is_not_overwritten(self) -> None:
        fields = (ApplyFormField(key="cl", label="Cover letter", kind=ApplyFormFieldKind.FILE),)
        answers = {"cl": ProposedAnswer("custom.txt", ApplyAnswerSource.MANUAL, 1.0)}
        propose_cover_letter_uploads(
            fields, answers, source=ApplyAnswerSource.TEMPLATE, confidence=0.6
        )
        assert answers["cl"].value == "custom.txt"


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

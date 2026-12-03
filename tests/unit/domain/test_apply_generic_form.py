"""Unit tests for the generic apply checklist (ADR 0037).

The template only works if the deterministic resolver can map its
keys/labels onto canonical slots — these tests pin that contract so a
label tweak cannot silently turn the checklist into blank fields.
"""

from __future__ import annotations

from collections.abc import Sequence

from job_tracker_api.domain.apply_answers import (
    AnswerContext,
    llm_candidate_fields,
    resolve_answers,
)
from job_tracker_api.domain.apply_artifacts import (
    COVER_LETTER_FILENAME,
    RESUME_FILENAME,
)
from job_tracker_api.domain.apply_forms import (
    APPLY_MAX_FIELDS,
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_generic_form import (
    GENERIC_FORM_FIELDS,
    generic_inspection,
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


def _fact(key: str, value: str) -> ProfileFact:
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
            PortfolioLink(kind=PortfolioLinkKind.GITHUB, url="https://github.com/ada"),
            PortfolioLink(kind=PortfolioLinkKind.WEBSITE, url="https://ada.dev"),
            PortfolioLink(kind=PortfolioLinkKind.EMAIL, url="mailto:ada@example.com"),
        ),
    )


def _facts() -> list[ProfileFact]:
    return [
        _fact("work_authorization", "Yes"),
        _fact("sponsorship", "No"),
        _fact("salary_expectation", "Negotiable"),
    ]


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


class TestGenericFormShape:
    def test_within_field_budget_and_unique_keys(self) -> None:
        assert len(GENERIC_FORM_FIELDS) <= APPLY_MAX_FIELDS
        keys = [field.key for field in GENERIC_FORM_FIELDS]
        assert len(keys) == len(set(keys))

    def test_every_field_is_optional(self) -> None:
        """The checklist is advisory — approve must never block on it."""
        assert all(not field.required for field in GENERIC_FORM_FIELDS)

    def test_generic_inspection_wraps_template(self) -> None:
        inspection = generic_inspection()
        assert inspection.fields == GENERIC_FORM_FIELDS


class TestGenericAnswerResolution:
    def test_basics_backed_fields_resolve(self) -> None:
        answers = _resolve(
            GENERIC_FORM_FIELDS,
            facts=[],
            basics=_basics(),
            has_resume=True,
            has_cover_letter=False,
        )
        assert answers["first_name"].value == "Ada"
        assert answers["first_name"].source is ApplyAnswerSource.RESUME
        assert answers["last_name"].value == "Lovelace"
        assert answers["full_name"].value == "Ada Lovelace"
        assert answers["email"].value == "ada@example.com"
        assert answers["location"].value == "London"
        assert answers["linkedin"].value == "https://linkedin.com/in/ada"
        assert answers["github"].value == "https://github.com/ada"
        assert answers["website"].value == "https://ada.dev"

    def test_fact_backed_fields_resolve(self) -> None:
        answers = _resolve(
            GENERIC_FORM_FIELDS,
            facts=_facts(),
            basics=_basics(),
            has_resume=True,
            has_cover_letter=False,
        )
        assert answers["work_authorization"].value == "Yes"
        assert answers["work_authorization"].source is ApplyAnswerSource.FACT
        assert answers["sponsorship"].value == "No"
        assert answers["salary_expectation"].value == "Negotiable"

    def test_file_fields_map_to_attachments(self) -> None:
        answers = _resolve(
            GENERIC_FORM_FIELDS,
            facts=[],
            basics=_basics(),
            has_resume=True,
            has_cover_letter=True,
        )
        assert answers["resume"].value == RESUME_FILENAME
        assert answers["resume"].source is ApplyAnswerSource.RESUME
        assert answers["cover_letter"].value == COVER_LETTER_FILENAME
        assert answers["cover_letter"].source is ApplyAnswerSource.COVER_LETTER

    def test_free_text_fields_have_no_deterministic_answer(self) -> None:
        answers = _resolve(
            GENERIC_FORM_FIELDS,
            facts=_facts(),
            basics=_basics(),
            has_resume=True,
            has_cover_letter=False,
        )
        assert "why_us" not in answers
        assert "additional_information" not in answers


class TestGenericLlmCandidates:
    def test_only_free_text_prompts_are_llm_eligible(self) -> None:
        answers = _resolve(
            GENERIC_FORM_FIELDS,
            facts=[],
            basics=_basics(),
            has_resume=True,
            has_cover_letter=False,
        )
        candidates = llm_candidate_fields(GENERIC_FORM_FIELDS, answers.keys())
        candidate_keys = {field.key for field in candidates}
        # Canonical slots stay fact-or-blank even when unanswered; only the
        # two free-text prompts may be drafted.
        assert candidate_keys == {"why_us", "additional_information"}
        assert all(
            field.kind in {ApplyFormFieldKind.TEXT, ApplyFormFieldKind.TEXTAREA}
            for field in candidates
        )

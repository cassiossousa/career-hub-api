"""Tests for match-text extraction: boilerplate stripping."""

from __future__ import annotations

from job_tracker_api.domain.matching_extract import (
    _candidate_evidence,
    _job_body_text,
)
from job_tracker_api.domain.portfolio import (
    PortfolioBasics,
    PortfolioContent,
    SkillGroup,
)


def test_legal_section_is_stripped_until_next_heading() -> None:
    text = _job_body_text(
        "Build great APIs.\n"
        "\n"
        "Equal Opportunity Employer\n"
        "We celebrate diversity and inclusion.\n"
        "\n"
        "Requirements\n"
        "- Python\n"
    )
    assert "diversity" not in text
    assert "Equal Opportunity" not in text
    assert "Build great APIs." in text
    assert "- Python" in text


def test_benefits_section_is_stripped() -> None:
    text = _job_body_text(
        "Ship code.\n"
        "Benefits\n"
        "- Health insurance\n"
        "- Gym membership\n"
        "Responsibilities\n"
        "- Write tests\n"
    )
    assert "Health insurance" not in text
    assert "Gym membership" not in text
    assert "- Write tests" in text
    # Non-boilerplate headings are dropped as noise but keep their section.
    assert "Responsibilities" not in text


def test_plain_description_passes_through() -> None:
    text = _job_body_text("Line one.\nLine two.\n")
    assert text == "Line one.\nLine two."


class TestCandidateEvidence:
    """Structured declarations weigh 1.0; prose-only mentions 0.5."""

    def test_declared_skill_gets_full_evidence(self) -> None:
        doc = PortfolioContent(
            basics=PortfolioBasics(full_name="C", headline="", subtitle="", location=""),
            skill_groups=(SkillGroup(category="infra", items=("Kubernetes",)),),
        )
        assert _candidate_evidence(doc)["kubernetes"] == 1.0

    def test_prose_only_token_gets_half_evidence(self) -> None:
        doc = PortfolioContent(
            basics=PortfolioBasics(full_name="C", headline="", subtitle="", location=""),
            summary="Worked with Kubernetes clusters daily.",
        )
        assert _candidate_evidence(doc)["kubernetes"] == 0.5

    def test_declared_token_in_prose_still_gets_full_evidence(self) -> None:
        doc = PortfolioContent(
            basics=PortfolioBasics(full_name="C", headline="", subtitle="", location=""),
            summary="Kubernetes everywhere.",
            skill_groups=(SkillGroup(category="infra", items=("Kubernetes",)),),
        )
        assert _candidate_evidence(doc)["kubernetes"] == 1.0

    def test_absent_token_has_no_evidence(self) -> None:
        doc = PortfolioContent(
            basics=PortfolioBasics(full_name="C", headline="", subtitle="", location=""),
        )
        assert "kubernetes" not in _candidate_evidence(doc)

    def test_prose_phrase_gets_half_evidence_under_canonical_key(self) -> None:
        doc = PortfolioContent(
            basics=PortfolioBasics(full_name="C", headline="", subtitle="", location=""),
            summary="Built machine learning pipelines.",
        )
        evidence = _candidate_evidence(doc)
        assert evidence["machine learning"] == 0.5
        assert "machine" not in evidence
        assert "learning" not in evidence


def test_legal_section_at_end_is_fully_stripped() -> None:
    text = _job_body_text(
        "Real requirements.\nEqual Opportunity Employer\nWe are an EEOC employer."
    )
    assert text == "Real requirements."

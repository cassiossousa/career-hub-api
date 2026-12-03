"""Tests for match-text extraction: boilerplate stripping."""

from __future__ import annotations

from job_tracker_api.domain.matching_extract import _job_body_text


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

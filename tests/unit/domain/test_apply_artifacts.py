"""Unit tests for apply-artifact renderers (resume/cover-letter text)."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.apply_artifacts import cover_letter_template, resume_to_text
from job_tracker_api.domain.portfolio_experience import ExperienceBullet, ExperienceEntry
from tests.support.fakes.builders import job, portfolio_basics, resume_content


class TestResumeToText:
    def test_renders_sections(self) -> None:
        content = resume_content()
        text = resume_to_text(content)
        assert "Cassio" in text
        assert "SUMMARY" in text
        assert "Tailored summary" in text


class TestCoverLetterTemplate:
    def test_renders_interest_summary_and_signature(self) -> None:
        content = resume_content()
        text = cover_letter_template(job=job(7), resume=content, basics=content.basics)
        assert "Job 7" in text
        assert "position at Acme" in text
        assert "Tailored summary" in text
        assert text.endswith("Cassio")

    def test_includes_recent_role_and_bullets(self) -> None:
        content = replace(
            resume_content(),
            experience=(
                ExperienceEntry(
                    company="Globex",
                    role="Backend Engineer",
                    start="2020-01",
                    location=None,
                    end=None,
                    bullets=(ExperienceBullet(text="Shipped payment APIs"),),
                ),
            ),
        )
        text = cover_letter_template(job=job(7), resume=content, basics=content.basics)
        assert "Backend Engineer" in text
        assert "Globex" in text
        assert "- Shipped payment APIs" in text

    def test_role_without_bullets_still_renders(self) -> None:
        content = replace(
            resume_content(),
            experience=(
                ExperienceEntry(
                    company="Globex",
                    role="Engineer",
                    location=None,
                    start="2020-01",
                    end=None,
                ),
            ),
        )
        text = cover_letter_template(job=job(7), resume=content, basics=content.basics)
        assert "worked as Engineer at Globex" in text

    def test_minimal_letter_without_resume(self) -> None:
        basics = portfolio_basics()
        text = cover_letter_template(job=job(7), resume=None, basics=basics)
        assert "position at Acme" in text
        assert "Cassio" in text

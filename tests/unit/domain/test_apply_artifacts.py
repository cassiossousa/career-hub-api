"""Unit tests for apply-artifact renderers (resume/cover-letter text)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from job_tracker_api.domain.apply_artifacts import (
    cover_letter_template,
    resume_to_text,
    submission_files,
)
from job_tracker_api.domain.apply_forms import COVER_LETTER_FILENAME, RESUME_FILENAME
from job_tracker_api.domain.cover_letters import CoverLetter
from job_tracker_api.domain.portfolio_content import (
    PortfolioBasics,
    PortfolioLink,
    PortfolioLinkKind,
    SkillGroup,
)
from job_tracker_api.domain.portfolio_experience import (
    ExperienceBullet,
    ExperienceEntry,
)
from job_tracker_api.domain.portfolio_projects import ProjectEntry
from job_tracker_api.domain.resumes import (
    CertificationEntry,
    EducationEntry,
    LanguageEntry,
    ResumeContent,
)
from job_tracker_api.domain.validation import ApplicationId, CoverLetterId
from tests.support.fakes.builders import job, portfolio_basics, resume_content

NOW = datetime(2026, 1, 1, tzinfo=UTC)


class TestResumeToText:
    def test_renders_sections(self) -> None:
        content = resume_content()
        text = resume_to_text(content)
        assert "Ada" in text
        assert "SUMMARY" in text
        assert "Tailored summary" in text


class TestCoverLetterTemplate:
    def test_renders_interest_summary_and_signature(self) -> None:
        content = resume_content()
        text = cover_letter_template(job=job(7), resume=content, basics=content.basics)
        assert "Job 7" in text
        assert "position at Acme" in text
        assert "Tailored summary" in text
        assert text.endswith("Ada")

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
        assert "Ada" in text


class TestSubmissionFiles:
    def test_keys_match_proposed_answer_filenames(self) -> None:
        files = submission_files(resume=resume_content(), cover_letter=None)
        assert list(files) == [RESUME_FILENAME]
        assert files[RESUME_FILENAME].startswith(b"Ada")

    def test_both_attachments_present(self) -> None:
        letter = CoverLetter(
            id=CoverLetterId(1),
            application_id=ApplicationId(1),
            locale="en",
            subject=None,
            body_text="Dear hiring team",
            created_at=NOW,
            updated_at=NOW,
        )
        files = submission_files(resume=resume_content(), cover_letter=letter)
        assert set(files) == {RESUME_FILENAME, COVER_LETTER_FILENAME}
        assert files[COVER_LETTER_FILENAME] == b"Dear hiring team"

    def test_no_documents_no_files(self) -> None:
        assert submission_files(resume=None, cover_letter=None) == {}


def _full_basics() -> PortfolioBasics:
    return PortfolioBasics(
        full_name="Ada Lovelace",
        headline="Backend Engineer",
        subtitle="Sub",
        location="Salvador, BR",
        links=(
            PortfolioLink(kind=PortfolioLinkKind.EMAIL, url="mailto:ada@example.com"),
            PortfolioLink(kind=PortfolioLinkKind.GITHUB, url="https://github.com/ada"),
        ),
    )


def _full_content() -> ResumeContent:
    return ResumeContent(
        locale="en",
        summary="Tailored summary",
        basics=_full_basics(),
        experience=(
            ExperienceEntry(
                company="Globex",
                role="Backend Engineer",
                location="Remote",
                start="2020-01",
                end="2023-12",
                bullets=(
                    ExperienceBullet(text="Shipped payment APIs"),
                    ExperienceBullet(text="Mentored two juniors"),
                    ExperienceBullet(text="Third bullet"),
                    ExperienceBullet(text="Fourth bullet"),
                ),
            ),
        ),
        education=(
            EducationEntry(
                institution="UFBA",
                degree="BSc",
                field_of_study="CS",
                start="2015-03",
                end="2019-12",
                details="GPA 9.0",
            ),
        ),
        skill_groups=(SkillGroup(category="backend", items=("Python", "FastAPI")),),
        certifications=(CertificationEntry(name="AWS SA", issuer="Amazon", year=2024),),
        projects=(
            ProjectEntry(
                slug="p1",
                title="Cool App",
                summary="Did things",
                repo_url="https://github.com/ada/app",
            ),
        ),
        languages=(
            LanguageEntry(name="Portuguese", proficiency="native"),
            LanguageEntry(name="English"),
        ),
    )


class TestGoldenRendering:
    def test_resume_to_text_full_document_is_golden(self) -> None:
        assert resume_to_text(_full_content()) == (
            "Ada Lovelace\n"
            "Backend Engineer\n"
            "Salvador, BR | mailto:ada@example.com | https://github.com/ada\n"
            "\n"
            "SUMMARY\n"
            "Tailored summary\n"
            "\n"
            "EXPERIENCE\n"
            "Backend Engineer @ Globex (2020-01 - 2023-12)\n"
            "Location: Remote\n"
            "- Shipped payment APIs\n"
            "- Mentored two juniors\n"
            "- Third bullet\n"
            "- Fourth bullet\n"
            "\n"
            "\n"
            "\n"
            "EDUCATION\n"
            "BSc, CS - UFBA (2015-03 - 2019-12)\n"
            "GPA 9.0\n"
            "\n"
            "\n"
            "SKILLS\n"
            "backend: Python, FastAPI\n"
            "\n"
            "\n"
            "CERTIFICATIONS\n"
            "AWS SA - Amazon - 2024\n"
            "\n"
            "\n"
            "PROJECTS\n"
            "Cool App\n"
            "Did things\n"
            "https://github.com/ada/app\n"
            "\n"
            "\n"
            "LANGUAGES\n"
            "Portuguese (native)\n"
            "English"
        )

    def test_cover_letter_template_full_document_is_golden(self) -> None:
        basics = _full_basics()
        assert cover_letter_template(job=job(7), resume=_full_content(), basics=basics) == (
            "I am writing to express my interest in the Job 7 position at Acme. "
            "Backend Engineer.\n"
            "\n"
            "Tailored summary\n"
            "\n"
            "In my most recent role as Backend Engineer at Globex, I:\n"
            "- Shipped payment APIs\n"
            "- Mentored two juniors\n"
            "- Third bullet\n"
            "\n"
            "I would welcome the opportunity to discuss how my experience "
            "can contribute to Acme.\n"
            "\n"
            "Ada Lovelace\n"
            "ada@example.com | https://github.com/ada"
        )

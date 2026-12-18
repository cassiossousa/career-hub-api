"""Unit tests for apply-artifact renderers (resume/cover-letter text)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime

from job_tracker_api.domain.apply_artifacts import (
    cover_letter_template,
    resume_to_text,
    submission_files,
)
from job_tracker_api.domain.apply_forms import COVER_LETTER_FILENAME, RESUME_FILENAME
from job_tracker_api.domain.content_tokens import DEV_YEARS_PLACEHOLDER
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


class TestSectionRenderingEdges:
    def test_empty_sections_are_omitted(self) -> None:
        text = resume_to_text(resume_content())
        for absent in (
            "EXPERIENCE",
            "EDUCATION",
            "SKILLS",
            "CERTIFICATIONS",
            "PROJECTS",
            "LANGUAGES",
        ):
            assert absent not in text
        assert "SUMMARY" in text

    def test_minimal_document_renders_name_summary_and_contact(self) -> None:
        text = resume_to_text(resume_content())
        lines = text.split("\n")
        assert lines[0] == "Ada"
        assert "SUMMARY" in lines

    def test_headline_and_contact_parts(self) -> None:
        content = replace(
            resume_content(),
            basics=PortfolioBasics(full_name="Ada", headline="  Engineer.  ", location="BR"),
        )
        text = resume_to_text(content)
        assert "Engineer." in text
        assert "BR" in text

    def test_experience_end_none_renders_present(self) -> None:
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
        text = resume_to_text(content)
        assert "Engineer @ Globex (2020-01 - present)" in text
        assert "Location:" not in text

    def test_education_period_combinations(self) -> None:
        base = resume_content()
        start_only = replace(
            base,
            education=(EducationEntry(institution="U", degree="BSc", start="2015-03"),),
        )
        assert "BSc,  - U (2015-03)" in resume_to_text(start_only)
        end_only = replace(
            base,
            education=(EducationEntry(institution="U", degree="BSc", end="2019-12"),),
        )
        assert "BSc,  - U (2019-12)" in resume_to_text(end_only)
        neither = replace(base, education=(EducationEntry(institution="U", degree="BSc"),))
        assert "BSc,  - U\n" in resume_to_text(neither) + "\n"

    def test_certification_optional_parts(self) -> None:
        base = resume_content()
        name_only = replace(base, certifications=(CertificationEntry(name="N"),))
        assert "\nN\n" in "\n" + resume_to_text(name_only) + "\n"
        issuer_only = replace(
            base, certifications=(CertificationEntry(name="N", issuer="I", year=None),)
        )
        assert "\nN - I\n" in "\n" + resume_to_text(issuer_only) + "\n"
        year_only = replace(base, certifications=(CertificationEntry(name="N", year=2020),))
        assert "\nN - 2020\n" in "\n" + resume_to_text(year_only) + "\n"

    def test_language_without_proficiency_renders_name_only(self) -> None:
        content = replace(resume_content(), languages=(LanguageEntry(name="English"),))
        assert "\nEnglish\n" in "\n" + resume_to_text(content) + "\n"
        assert "English (" not in resume_to_text(content)

    def test_project_without_repo_url_omits_url_line(self) -> None:
        content = replace(
            resume_content(),
            projects=(ProjectEntry(slug="s", title="T", summary="S"),),
        )
        section = resume_to_text(content).split("PROJECTS\n", 1)[1]
        assert section.startswith("T\nS")

    def test_skill_group_without_items_renders_empty_join(self) -> None:
        content = replace(resume_content(), skill_groups=(SkillGroup(category="c"),))
        assert resume_to_text(content).endswith("SKILLS\nc:")

    def test_resume_text_truncated_at_max_chars(self) -> None:
        content = replace(
            resume_content(),
            projects=tuple(
                ProjectEntry(slug=f"p{i}", title=f"T{i}", summary="s" * 1900) for i in range(200)
            ),
        )
        text = resume_to_text(content)
        assert len(text) == 30_000

    def test_letter_signature_strips_mailto_only_for_email_links(self) -> None:
        basics = PortfolioBasics(
            full_name="Ada",
            links=(
                PortfolioLink(kind=PortfolioLinkKind.EMAIL, url="mailto:ada@x.com"),
                PortfolioLink(kind=PortfolioLinkKind.GITHUB, url="https://gh.example/ada"),
            ),
        )
        text = cover_letter_template(job=job(7), resume=None, basics=basics)
        assert text.endswith("ada@x.com | https://gh.example/ada")

    def test_letter_signature_without_links_is_name_only(self) -> None:
        basics = PortfolioBasics(full_name="Ada")
        text = cover_letter_template(job=job(7), resume=None, basics=basics)
        assert text.endswith("\n\nAda")

    def test_letter_omits_experience_paragraph_when_no_experience(self) -> None:
        content = replace(resume_content(), experience=())
        text = cover_letter_template(job=job(7), resume=content, basics=content.basics)
        assert "most recent role" not in text

    def test_letter_headline_trailing_period_not_doubled(self) -> None:
        basics = PortfolioBasics(full_name="Ada", headline="Senior Engineer.")
        text = cover_letter_template(job=job(7), resume=None, basics=basics)
        assert "Senior Engineer.." not in text
        assert "Senior Engineer." in text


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


class TestArtifactEdgeRendering:
    def test_education_comma_field_collapses_double_comma(self) -> None:
        content = replace(
            resume_content(),
            education=(EducationEntry(institution="U", degree="BSc", field_of_study=","),),
        )
        text = resume_to_text(content)
        assert "BSc, - U" in text
        assert ", ," not in text

    def test_signature_keeps_mailto_prefix_on_non_email_links(self) -> None:
        basics = PortfolioBasics(
            full_name="Ada",
            links=(PortfolioLink(kind=PortfolioLinkKind.GITHUB, url="mailto:ada@x.com"),),
        )
        text = cover_letter_template(job=job(7), resume=None, basics=basics)
        assert text.endswith("mailto:ada@x.com")

    def test_letter_headline_trailing_x_is_preserved(self) -> None:
        basics = PortfolioBasics(full_name="Ada", headline="Dev X")
        text = cover_letter_template(job=job(7), resume=None, basics=basics)
        assert " Dev X." in text


class TestContentTokenResolution:
    TODAY = date(2026, 12, 18)

    def _token_content(self) -> ResumeContent:
        return replace(
            resume_content(),
            summary=f"Engineer with {DEV_YEARS_PLACEHOLDER}+ years",
        )

    def test_resume_to_text_resolves_dev_years(self) -> None:
        text = resume_to_text(self._token_content(), today=self.TODAY)
        assert "Engineer with 11+ years" in text
        assert DEV_YEARS_PLACEHOLDER not in text

    def test_cover_letter_template_resolves_resume_and_basics(self) -> None:
        content = self._token_content()
        basics = PortfolioBasics(full_name="Ada", headline=f"{DEV_YEARS_PLACEHOLDER} yrs")
        text = cover_letter_template(job=job(7), resume=content, basics=basics, today=self.TODAY)
        assert "Engineer with 11+ years" in text
        assert "11 yrs." in text

    def test_submission_files_resolves_resume_and_letter_body(self) -> None:
        letter = CoverLetter(
            id=CoverLetterId(1),
            application_id=ApplicationId(1),
            locale="en",
            subject=None,
            body_text=f"I have {DEV_YEARS_PLACEHOLDER} years of experience",
            created_at=NOW,
            updated_at=NOW,
        )
        files = submission_files(
            resume=self._token_content(), cover_letter=letter, today=self.TODAY
        )
        assert b"Engineer with 11+ years" in files[RESUME_FILENAME]
        assert files[COVER_LETTER_FILENAME] == b"I have 11 years of experience"

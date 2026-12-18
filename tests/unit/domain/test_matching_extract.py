"""Tests for match-text extraction: boilerplate stripping."""

from __future__ import annotations

from job_tracker_api.domain.job_documents import (
    JobDraft,
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import (
    JobArea,
    JobLevel,
    JobSource,
)
from job_tracker_api.domain.matching_extract import (
    _candidate_evidence,
    _experience_sections,
    _job_body_text,
    _job_phrase_ngrams,
    _job_term_fields,
    _project_sections,
    _resume_tail_sections,
    _text_ngrams,
)
from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ExperienceEntry,
    PortfolioBasics,
    PortfolioContent,
    ProjectEntry,
    SkillGroup,
)
from job_tracker_api.domain.resumes import (
    CertificationEntry,
    EducationEntry,
    LanguageEntry,
    ResumeContent,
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

    def test_project_technologies_get_full_evidence(self) -> None:
        doc = PortfolioContent(
            basics=PortfolioBasics(full_name="C", headline="", subtitle="", location=""),
            projects=(
                ProjectEntry(
                    slug="api",
                    title="API",
                    summary="API service",
                    technologies=("Kubernetes",),
                ),
            ),
        )
        assert _candidate_evidence(doc)["kubernetes"] == 1.0

    def test_experience_bullet_text_is_prose_evidence(self) -> None:
        doc = PortfolioContent(
            basics=PortfolioBasics(full_name="C", headline="", subtitle="", location=""),
            experience=(
                ExperienceEntry(
                    company="Acme",
                    role="Engineer",
                    location=None,
                    start="2023-01",
                    end=None,
                    bullets=(ExperienceBullet(text="Migrated services to Kubernetes"),),
                ),
            ),
        )
        assert _candidate_evidence(doc)["kubernetes"] == 0.5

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


def _basics() -> PortfolioBasics:
    return PortfolioBasics(
        full_name="Ada",
        headline="Backend developer",
        subtitle="",
        location="",
    )


def _entry(location: str | None) -> ExperienceEntry:
    return ExperienceEntry(
        company="Acme",
        role="Engineer",
        location=location,
        start="2023-01",
        end=None,
        bullets=(
            ExperienceBullet(text="Alpha work"),
            ExperienceBullet(text="Beta work"),
        ),
    )


def test_bullet_text_joins_bullets_with_single_space() -> None:
    doc = PortfolioContent(basics=_basics(), experience=(_entry(None),))
    section = _experience_sections(doc)[0]
    assert "Alpha work Beta work" in section
    assert "XX" not in section


def test_experience_section_keeps_location() -> None:
    doc = PortfolioContent(basics=_basics(), experience=(_entry("Remote"),))
    assert _experience_sections(doc)[0] == ("Engineer Acme Remote Alpha work Beta work")


def test_experience_section_without_location_has_no_placeholder() -> None:
    doc = PortfolioContent(basics=_basics(), experience=(_entry(None),))
    assert _experience_sections(doc)[0] == "Engineer Acme Alpha work Beta work"


def _draft(requirements: tuple[Requirement, ...]) -> JobDraft:
    return JobDraft(
        source=JobSource.MANUAL,
        url="https://example.com/job/1",
        title="Engineer",
        company="Acme",
        location="Remote",
        area=JobArea.BACKEND,
        level=JobLevel.MID,
        description="",
        requirements=requirements,
    )


def _req(text: str) -> Requirement:
    return Requirement(
        text=text,
        classification=RequirementClassification.PROVEN,
        weight=1,
    )


def test_phrase_ngrams_include_two_token_requirement() -> None:
    job = _draft((_req("zebra yak"),))
    assert ("zebra", "yak") in _job_phrase_ngrams(job)


def test_phrase_ngrams_include_ten_token_requirement() -> None:
    text = "quokka numbat dingo emu koala panda otter beaver wombat wallaby"
    job = _draft((_req(text),))
    assert ("quokka", "numbat") in _job_phrase_ngrams(job)


def test_phrase_ngrams_exclude_eleven_token_requirement() -> None:
    text = "axolotl gecko iguana chameleon salamander newt toad frog lizard snake turtle"
    job = _draft((_req(text),))
    assert ("axolotl", "gecko") not in _job_phrase_ngrams(job)


def test_job_term_fields_weights_title_three_times_body() -> None:
    job = JobDraft(
        source=JobSource.MANUAL,
        url="https://example.com/job/1",
        title="Zebra Yak",
        company="Acme",
        location="Remote",
        area=JobArea.BACKEND,
        level=JobLevel.MID,
        description="We need quokka numbat dingo expertise daily.",
        requirements=(),
    )
    fields = _job_term_fields(job)
    assert [weight for _, weight in fields] == [3.0, 1.0]


def test_job_term_fields_skip_empty_body() -> None:
    job = _draft(())
    fields = _job_term_fields(job)
    assert len(fields) == 1
    assert fields[0][1] == 3.0


def test_project_sections_join_highlights_and_topics() -> None:
    doc = PortfolioContent(
        basics=_basics(),
        projects=(
            ProjectEntry(
                slug="p",
                title="Title",
                summary="Summary",
                highlights=("h1", "h2"),
                topics=("t1", "t2"),
            ),
        ),
    )
    assert _project_sections(doc) == ["Title Summary h1 h2 t1 t2"]


def test_resume_tail_sections_exact_strings() -> None:
    doc = ResumeContent(
        locale="en",
        summary="Backend developer",
        basics=_basics(),
        education=(
            EducationEntry(
                institution="MIT",
                degree="BS",
                field_of_study="CS",
                details="Honors",
            ),
            EducationEntry(institution="Stanford", degree="MS"),
        ),
        certifications=(
            CertificationEntry(name="AWS SA", issuer="Amazon"),
            CertificationEntry(name="CKA"),
        ),
        languages=(
            LanguageEntry(name="English", proficiency="Fluent"),
            LanguageEntry(name="Portuguese"),
        ),
    )
    assert _resume_tail_sections(doc) == [
        "MIT BS CS Honors",
        "Stanford MS",
        "AWS SA Amazon",
        "CKA",
        "English Fluent",
        "Portuguese",
    ]


def test_text_ngrams_exact_for_four_tokens() -> None:
    ngrams = _text_ngrams(["zebra yak quokka numbat"])
    assert ngrams == frozenset(
        {
            ("zebra", "yak"),
            ("yak", "quokka"),
            ("quokka", "numbat"),
            ("zebra", "yak", "quokka"),
            ("yak", "quokka", "numbat"),
        }
    )

"""Deterministic tailoring suggestions + anti-fabrication guards."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.job_documents import (
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import (
    JobArea,
    JobFilterResult,
    JobLevel,
    JobSource,
)
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.matching import (
    MatchAlgorithm,
    MatchBaseline,
    MatchBaselineKind,
    MatchResult,
    RequirementMatch,
)
from job_tracker_api.domain.portfolio_content import (
    PortfolioBasics,
    PortfolioLink,
    PortfolioLinkKind,
)
from job_tracker_api.domain.portfolio_experience import (
    ExperienceBullet,
    ExperienceEntry,
)
from job_tracker_api.domain.resume_entries import (
    CertificationEntry,
    EducationEntry,
    LanguageEntry,
)
from job_tracker_api.domain.resume_tailoring import (
    TailoringGuidance,
    guard_report,
    suggest_tailoring,
    validate_tailored_resume,
)
from job_tracker_api.domain.resumes import ResumeContent
from job_tracker_api.domain.validation import JobId
from tests.support.fakes.builders import NOW


def _job() -> Job:
    return Job(
        id=JobId(1),
        source=JobSource.MANUAL,
        url="https://example.com/j1",
        title="Senior Backend Engineer",
        company="Acme",
        location="Remote",
        area=JobArea.BACKEND,
        level=JobLevel.SENIOR,
        external_id=None,
        contract_type=None,
        description="We need Kubernetes and Go experience.",
        remote=True,
        salary_min=None,
        salary_max=None,
        currency="USD",
        posted_at=NOW,
        last_seen_at=None,
        closed_at=None,
        requirements=(
            Requirement(
                text="5+ years backend",
                classification=RequirementClassification.PARTIAL,
                weight=2,
            ),
            Requirement(
                text="Kubernetes",
                classification=RequirementClassification.UNPROVEN,
                weight=1,
            ),
        ),
        filter_result=JobFilterResult.UNEVALUATED,
        tags=(),
        created_at=NOW,
    )


def _match(*, missing: tuple[str, ...] = (), matched: tuple[str, ...] = ()) -> MatchResult:
    return MatchResult(
        score=42,
        algorithm=MatchAlgorithm.HYBRID,
        components={},
        matched_terms=matched,
        missing_terms=missing,
        requirements=(
            RequirementMatch(text="5+ years backend", weight=2, matched=True, score=10),
            RequirementMatch(text="Kubernetes", weight=1, matched=False, score=0),
        ),
        baseline=MatchBaseline(kind=MatchBaselineKind.RESUME, locale="en"),
    )


def _resume() -> ResumeContent:
    return ResumeContent(
        locale="en",
        summary="Backend engineer",
        basics=PortfolioBasics(
            full_name="Cassio",
            links=(PortfolioLink(kind=PortfolioLinkKind.WEBSITE, url="https://cassio.dev"),),
        ),
        experience=(
            ExperienceEntry(
                company="Acme",
                role="Engineer",
                location=None,
                start="2020-01",
                end=None,
                present=True,
                bullets=(ExperienceBullet(text="Built APIs", skills=("Python",)),),
            ),
        ),
        education=(EducationEntry(institution="UFBA", degree="BS"),),
        certifications=(CertificationEntry(name="CKA", issuer="CNCF", year=2024),),
        languages=(LanguageEntry(name="Portuguese", proficiency="native"),),
    )


class TestSuggestTailoring:
    def test_surfaces_missing_terms_and_unmet_requirements(self) -> None:
        suggestions = suggest_tailoring(_job(), _match(missing=("kubernetes", "grpc")))
        assert "kubernetes" in suggestions.missing_terms
        assert "grpc" in suggestions.missing_terms
        assert [req.text for req in suggestions.unmet_requirements] == ["Kubernetes"]
        assert "kubernetes" in suggestions.suggested_skill_terms
        assert "grpc" not in suggestions.suggested_skill_terms

    def test_guidance_codes_always_include_review(self) -> None:
        suggestions = suggest_tailoring(_job(), _match())
        assert TailoringGuidance.REVIEW_BEFORE_SUBMIT in suggestions.guidance
        assert TailoringGuidance.KEEP_FACTS_UNCHANGED in suggestions.guidance

    def test_resume_baseline_adds_summary_guidance(self) -> None:
        suggestions = suggest_tailoring(_job(), _match())
        assert TailoringGuidance.STRENGTHEN_SUMMARY in suggestions.guidance

    def test_matched_terms_add_emphasis_guidance(self) -> None:
        suggestions = suggest_tailoring(_job(), _match(matched=("python",)))
        assert TailoringGuidance.EMPHASIZE_MATCHED_TERMS in suggestions.guidance


class TestValidateTailoredResume:
    def test_identical_document_passes(self) -> None:
        base = _resume()
        assert validate_tailored_resume(base, base) == ()

    def test_reworded_bullets_and_summary_pass(self) -> None:
        base = _resume()
        candidate = replace(
            base,
            summary="Senior backend engineer crafting reliable APIs",
            experience=(
                replace(
                    base.experience[0],
                    bullets=(ExperienceBullet(text="Designed payment APIs", skills=("Go",)),),
                ),
            ),
        )
        assert validate_tailored_resume(base, candidate) == ()

    def test_name_change_is_flagged(self) -> None:
        base = _resume()
        candidate = replace(
            base,
            basics=replace(base.basics, full_name="Someone Else"),
        )
        assert "name_changed" in validate_tailored_resume(base, candidate)

    def test_new_employer_is_flagged(self) -> None:
        base = _resume()
        candidate = replace(
            base,
            experience=(
                *base.experience,
                ExperienceEntry(
                    company="FakeCorp",
                    role="CTO",
                    location=None,
                    start="2024-01",
                    end=None,
                ),
            ),
        )
        assert "experience_entries_changed" in validate_tailored_resume(base, candidate)

    def test_changed_dates_are_flagged(self) -> None:
        base = _resume()
        candidate = replace(
            base,
            experience=(replace(base.experience[0], start="2019-01"),),
        )
        assert "experience_entries_changed" in validate_tailored_resume(base, candidate)

    def test_new_link_is_flagged(self) -> None:
        base = _resume()
        candidate = replace(
            base,
            basics=replace(
                base.basics,
                links=(
                    *base.basics.links,
                    PortfolioLink(kind=PortfolioLinkKind.OTHER, url="https://evil.example"),
                ),
            ),
        )
        assert "links_changed" in validate_tailored_resume(base, candidate)

    def test_locale_change_is_flagged(self) -> None:
        base = _resume()
        candidate = replace(base, locale="pt-BR")
        assert "locale_changed" in validate_tailored_resume(base, candidate)

    def test_guard_report_serializable(self) -> None:
        report = guard_report(["name_changed", "name_changed"])
        assert report == {"passed": False, "violations": ["name_changed"]}
        assert guard_report([]) == {"passed": True, "violations": []}

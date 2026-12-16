"""Domain tests for the resume document model."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from job_tracker_api.domain.portfolio import PortfolioBasics
from job_tracker_api.domain.portfolio_content import SkillGroup
from job_tracker_api.domain.portfolio_experience import ExperienceEntry
from job_tracker_api.domain.portfolio_projects import ProjectEntry
from job_tracker_api.domain.resumes import (
    CertificationEntry,
    EducationEntry,
    LanguageEntry,
    Resume,
    ResumeContent,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    DomainValidationError,
    ResumeId,
)

NOW = datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)


def _basics() -> PortfolioBasics:
    return PortfolioBasics(
        full_name="Ada",
        headline="Dev",
        subtitle="Sub",
        location="BR",
    )


def _content() -> ResumeContent:
    return ResumeContent(locale="en", summary="Summary", basics=_basics())


class TestResumeContent:
    def test_minimal_document(self) -> None:
        content = _content()
        assert content.locale == "en"
        assert content.summary == "Summary"
        assert content.education == ()

    def test_locale_is_validated(self) -> None:
        with pytest.raises(DomainValidationError):
            ResumeContent(locale="EN", summary="s", basics=_basics())
        with pytest.raises(DomainValidationError):
            ResumeContent(locale="", summary="s", basics=_basics())
        assert ResumeContent(locale=" pt-BR ", summary="s", basics=_basics()).locale == "pt-BR"

    def test_roundtrip_dict(self) -> None:
        content = ResumeContent(
            locale="pt-BR",
            summary="Resumo",
            basics=_basics(),
            education=(
                EducationEntry(
                    institution="UFBA",
                    degree="BSc",
                    field_of_study="CS",
                    start="2019-03",
                    end="2023-12",
                ),
            ),
            certifications=(CertificationEntry(name="AWS SA", issuer="Amazon", year=2024),),
            languages=(LanguageEntry(name="Portuguese", proficiency="native"),),
        )
        restored = ResumeContent.from_dict(content.to_dict())
        assert restored == content
        assert restored.to_dict()["locale"] == "pt-BR"

    def test_education_month_validation(self) -> None:
        with pytest.raises(DomainValidationError):
            EducationEntry(institution="X", degree="D", start="2019-13")
        with pytest.raises(DomainValidationError):
            EducationEntry(
                institution="X",
                degree="D",
                start="2020-01",
                end="2019-01",
            )

    def test_certification_year_bounds(self) -> None:
        with pytest.raises(DomainValidationError):
            CertificationEntry(name="X", year=1800)
        with pytest.raises(DomainValidationError):
            CertificationEntry(name="X", year=True)

    def test_collection_bounds(self) -> None:
        with pytest.raises(DomainValidationError):
            ResumeContent(
                locale="en",
                summary="s",
                basics=_basics(),
                languages=tuple(LanguageEntry(name=f"L{i}") for i in range(51)),
            )

    def test_experience_bound_reports_name_limit_and_unit(self) -> None:
        entries = tuple(
            ExperienceEntry(company=f"C{i}", role="Dev", location=None, start="2020-01", end=None)
            for i in range(101)
        )
        with pytest.raises(DomainValidationError) as excinfo:
            ResumeContent(locale="en", summary="s", basics=_basics(), experience=entries)
        assert str(excinfo.value) == "experience must have at most 100 entries"

    def test_education_bound_reports_name_limit_and_unit(self) -> None:
        entries = tuple(EducationEntry(institution=f"U{i}", degree="BSc") for i in range(51))
        with pytest.raises(DomainValidationError) as excinfo:
            ResumeContent(locale="en", summary="s", basics=_basics(), education=entries)
        assert str(excinfo.value) == "education must have at most 50 entries"

    def test_skill_groups_bound_reports_name_limit_and_unit(self) -> None:
        entries = tuple(SkillGroup(category=f"group-{i}") for i in range(51))
        with pytest.raises(DomainValidationError) as excinfo:
            ResumeContent(locale="en", summary="s", basics=_basics(), skill_groups=entries)
        assert str(excinfo.value) == "skill_groups must have at most 50 groups"

    def test_certifications_bound_reports_name_limit_and_unit(self) -> None:
        entries = tuple(CertificationEntry(name=f"Cert {i}") for i in range(51))
        with pytest.raises(DomainValidationError) as excinfo:
            ResumeContent(locale="en", summary="s", basics=_basics(), certifications=entries)
        assert str(excinfo.value) == "certifications must have at most 50 entries"

    def test_projects_bound_reports_name_limit_and_unit(self) -> None:
        entries = tuple(ProjectEntry(slug=f"p{i}", title=f"P{i}", summary="s") for i in range(201))
        with pytest.raises(DomainValidationError) as excinfo:
            ResumeContent(locale="en", summary="s", basics=_basics(), projects=entries)
        assert str(excinfo.value) == "projects must have at most 200 entries"

    def test_languages_bound_reports_name_limit_and_unit(self) -> None:
        entries = tuple(LanguageEntry(name=f"Lang {i}") for i in range(51))
        with pytest.raises(DomainValidationError) as excinfo:
            ResumeContent(locale="en", summary="s", basics=_basics(), languages=entries)
        assert str(excinfo.value) == "languages must have at most 50 entries"

    def test_schema_version_rejects_bool_and_negative(self) -> None:
        for bad in (True, -1):
            with pytest.raises(DomainValidationError) as excinfo:
                ResumeContent(locale="en", summary="s", basics=_basics(), schema_version=bad)
            assert "schema_version must be a non-negative integer" in str(excinfo.value)

    def test_missing_required_fields_rejected(self) -> None:
        with pytest.raises((KeyError, DomainValidationError)):
            ResumeContent.from_dict({"basics": {}})


class TestResume:
    def test_aware_datetimes_required(self) -> None:
        naive = datetime(2025, 1, 1)  # noqa: DTZ001 — intentionally naive for the test
        with pytest.raises(DomainValidationError):
            Resume(
                id=ResumeId(1),
                application_id=ApplicationId(1),
                content=_content(),
                submitted_at=None,
                created_at=naive,
                updated_at=NOW,
            )

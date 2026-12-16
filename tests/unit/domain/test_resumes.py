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

    def test_at_limit_collections_are_accepted(self) -> None:
        content = ResumeContent(
            locale="en",
            summary="s",
            basics=_basics(),
            experience=tuple(
                ExperienceEntry(
                    company=f"C{i}", role="Dev", location=None, start="2020-01", end=None
                )
                for i in range(100)
            ),
            education=tuple(EducationEntry(institution=f"U{i}", degree="B") for i in range(50)),
            skill_groups=tuple(SkillGroup(category=f"g-{i}") for i in range(50)),
            certifications=tuple(CertificationEntry(name=f"C{i}") for i in range(50)),
            projects=tuple(
                ProjectEntry(slug=f"p{i}", title=f"P{i}", summary="s") for i in range(200)
            ),
            languages=tuple(LanguageEntry(name=f"L{i}") for i in range(50)),
        )
        assert len(content.experience) == 100
        assert len(content.projects) == 200

    def test_schema_version_rejects_non_int_types(self) -> None:
        content = _content()
        for bad in ("1", 1.5, None):
            object.__setattr__(content, "schema_version", bad)
            with pytest.raises(DomainValidationError):
                ResumeContent.__post_init__(content)

    def test_to_dict_golden_all_fields(self) -> None:
        content = ResumeContent(
            locale="en",
            summary="Sum",
            basics=_basics(),
            experience=(
                ExperienceEntry(
                    company="Acme", role="Dev", location="BR", start="2020-01", end=None
                ),
            ),
            education=(
                EducationEntry(
                    institution="UFBA",
                    degree="BSc",
                    field_of_study="CS",
                    start="2019-03",
                    end="2023-12",
                    details="d",
                ),
            ),
            skill_groups=(SkillGroup(category="python"),),
            certifications=(CertificationEntry(name="AWS", issuer="Amazon", year=2024, url="u"),),
            projects=(ProjectEntry(slug="p1", title="T", summary="s"),),
            languages=(LanguageEntry(name="PT", proficiency="native"),),
            schema_version=1,
        )
        assert content.to_dict() == {
            "locale": "en",
            "summary": "Sum",
            "basics": _basics().to_dict(),
            "experience": [
                {
                    "company": "Acme",
                    "role": "Dev",
                    "location": "BR",
                    "start": "2020-01",
                    "end": None,
                    "present": False,
                    "bullets": [],
                }
            ],
            "education": [
                {
                    "institution": "UFBA",
                    "degree": "BSc",
                    "field_of_study": "CS",
                    "start": "2019-03",
                    "end": "2023-12",
                    "details": "d",
                }
            ],
            "skill_groups": [{"category": "python", "items": []}],
            "certifications": [{"name": "AWS", "issuer": "Amazon", "year": 2024, "url": "u"}],
            "projects": [
                {
                    "slug": "p1",
                    "title": "T",
                    "summary": "s",
                    "highlights": [],
                    "repo_url": None,
                    "demo_url": None,
                    "featured": False,
                    "technologies": [],
                    "topics": [],
                    "category": None,
                    "stars": None,
                }
            ],
            "languages": [{"name": "PT", "proficiency": "native"}],
            "schema_version": 1,
        }

    def test_from_dict_non_list_collections_become_empty(self) -> None:
        content = ResumeContent.from_dict(
            {"locale": "en", "summary": "s", "basics": _basics().to_dict(), "experience": "nope"}
        )
        assert content.experience == ()
        assert content.projects == ()

    def test_from_dict_preserves_schema_version(self) -> None:
        content = _content()
        restored = ResumeContent.from_dict(content.to_dict())
        assert restored.schema_version == content.schema_version


class TestResumeEntries:
    def test_education_same_month_start_end_allowed(self) -> None:
        entry = EducationEntry(institution="X", degree="D", start="2020-01", end="2020-01")
        assert entry.start == "2020-01"

    def test_education_end_without_start_allowed(self) -> None:
        entry = EducationEntry(institution="X", degree="D", end="2020-01")
        assert entry.end == "2020-01"

    def test_education_invalid_end_month_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            EducationEntry(institution="X", degree="D", end="2020-13")

    def test_education_institution_and_details_bounds(self) -> None:
        with pytest.raises(DomainValidationError):
            EducationEntry(institution="i" * 201, degree="D")
        with pytest.raises(DomainValidationError):
            EducationEntry(institution="X", degree="D", details="d" * 2001)
        ok = EducationEntry(institution="i" * 200, degree="D", details="d" * 2000)
        assert ok.details == "d" * 2000

    def test_education_from_dict_optional_coercion(self) -> None:
        entry = EducationEntry.from_dict(
            {
                "institution": "X",
                "degree": "D",
                "field_of_study": 123,
                "start": "2020-01",
                "end": "2023-12",
                "details": ["x"],
            }
        )
        assert entry.field_of_study is None
        assert entry.details == str(["x"])

    def test_education_from_dict_bad_month_raises(self) -> None:
        with pytest.raises(DomainValidationError):
            EducationEntry.from_dict({"institution": "X", "degree": "D", "end": 2020})

    def test_certification_year_edges(self) -> None:
        assert CertificationEntry(name="X", year=1900).year == 1900
        assert CertificationEntry(name="X", year=2100).year == 2100
        with pytest.raises(DomainValidationError):
            CertificationEntry(name="X", year=1899)
        with pytest.raises(DomainValidationError):
            CertificationEntry(name="X", year=2101)

    def test_certification_text_bounds(self) -> None:
        with pytest.raises(DomainValidationError):
            CertificationEntry(name="n" * 201)
        with pytest.raises(DomainValidationError):
            CertificationEntry(name="X", issuer="i" * 201)
        with pytest.raises(DomainValidationError):
            CertificationEntry(name="X", url="u" * 2001)
        ok = CertificationEntry(name="n" * 200, issuer="i" * 200, url="u" * 2000)
        assert ok.issuer == "i" * 200

    def test_language_bounds_and_from_dict(self) -> None:
        with pytest.raises(DomainValidationError):
            LanguageEntry(name="n" * 101)
        with pytest.raises(DomainValidationError):
            LanguageEntry(name="X", proficiency="p" * 101)
        entry = LanguageEntry.from_dict({"name": "PT", "proficiency": 5})
        assert entry.proficiency == "5"
        assert LanguageEntry.from_dict({"name": "PT"}).proficiency is None

    def test_entry_to_dict_golden(self) -> None:
        assert EducationEntry(institution="X", degree="D").to_dict() == {
            "institution": "X",
            "degree": "D",
            "field_of_study": None,
            "start": None,
            "end": None,
            "details": None,
        }
        assert CertificationEntry(name="C").to_dict() == {
            "name": "C",
            "issuer": None,
            "year": None,
            "url": None,
        }
        assert LanguageEntry(name="L").to_dict() == {"name": "L", "proficiency": None}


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

    def test_submitted_at_must_be_aware(self) -> None:
        naive = datetime(2025, 1, 1)  # noqa: DTZ001 — intentionally naive for the test
        with pytest.raises(DomainValidationError):
            Resume(
                id=ResumeId(1),
                application_id=ApplicationId(1),
                content=_content(),
                submitted_at=naive,
                created_at=NOW,
                updated_at=NOW,
            )

    def test_updated_at_must_be_aware(self) -> None:
        naive = datetime(2025, 1, 1)  # noqa: DTZ001 — intentionally naive for the test
        with pytest.raises(DomainValidationError):
            Resume(
                id=ResumeId(1),
                application_id=ApplicationId(1),
                content=_content(),
                submitted_at=None,
                created_at=NOW,
                updated_at=naive,
            )

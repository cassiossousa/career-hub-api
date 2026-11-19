"""Domain tests for the resume document model."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from job_tracker_api.domain.portfolio import PortfolioBasics
from job_tracker_api.domain.resume_entries import (
    CertificationEntry,
    EducationEntry,
    LanguageEntry,
)
from job_tracker_api.domain.resumes import Resume, ResumeContent
from job_tracker_api.domain.validation import (
    ApplicationId,
    DomainValidationError,
    ResumeId,
)

NOW = datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)


def _basics() -> PortfolioBasics:
    return PortfolioBasics(
        full_name="Cassio",
        headline="Dev",
        subtitle="Sub",
        username="cassi",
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

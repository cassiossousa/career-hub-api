"""Job domain invariant tests: drafts, patches, requirements, filters."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import cast

import pytest

from job_tracker_api.domain import jobs as job_domain
from job_tracker_api.domain import validation as val
from tests.support.fakes.builders import job as make_job


def _base_draft() -> job_domain.JobDraft:
    return job_domain.JobDraft(
        source=job_domain.JobSource.MANUAL,
        url="https://example.com/job/1",
        title="Backend Dev",
        company="Acme",
        location="Salvador",
        area=job_domain.JobArea.BACKEND,
        level=job_domain.JobLevel.JUNIOR,
    )


class TestJobDomain:
    def test_draft_minimal_valid(self) -> None:
        draft = _base_draft()
        assert draft.currency == "BRL"
        assert draft.remote is False
        assert draft.filter_result is job_domain.JobFilterResult.UNEVALUATED
        assert draft.description == ""

    def test_draft_rejects_bad_enums_and_empty_fields(self) -> None:
        with pytest.raises(ValueError, match="not a valid"):
            job_domain.JobSource("not-a-source")
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), title="  ")
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), url="x" * 2001)
        with pytest.raises(ValueError, match="not a valid"):
            job_domain.JobArea("wizard")

    def test_draft_salary_and_currency_validation(self) -> None:
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), salary_min=-1)
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), salary_max=-5)
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), salary_min=100, salary_max=50)
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), currency="US")
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), currency="US1")
        assert replace(_base_draft(), currency="usd").currency == "USD"

    def test_draft_posted_at_requires_tz(self) -> None:
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), posted_at=datetime(2025, 1, 1))  # noqa: DTZ001
        aware = datetime(2025, 1, 1, tzinfo=UTC)
        assert replace(_base_draft(), posted_at=aware).posted_at == aware

    def test_draft_optional_text_cleaning(self) -> None:
        draft = replace(_base_draft(), external_id="  ext-1 ", contract_type="  CLT  ")
        assert draft.external_id == "ext-1"
        assert draft.contract_type == "CLT"
        assert replace(_base_draft(), external_id="   ").external_id is None

    def test_requirement_validation(self) -> None:
        req = job_domain.Requirement(
            text="Python", classification=job_domain.RequirementClassification.PROVEN, weight=7
        )
        assert req.classification is job_domain.RequirementClassification.PROVEN
        assert req.weight == 7
        with pytest.raises(val.DomainValidationError):
            job_domain.Requirement(
                text=" ", classification=job_domain.RequirementClassification.PROVEN
            )
        with pytest.raises(val.DomainValidationError):
            job_domain.Requirement(
                text="x", classification=job_domain.RequirementClassification.PROVEN, weight=0
            )
        with pytest.raises(val.DomainValidationError):
            job_domain.Requirement(
                text="x", classification=job_domain.RequirementClassification.PROVEN, weight=11
            )
        with pytest.raises(val.DomainValidationError):
            job_domain.Requirement(
                text="x" * 501, classification=job_domain.RequirementClassification.PROVEN
            )
        many = tuple(
            job_domain.Requirement(
                text=f"r{i}", classification=job_domain.RequirementClassification.PARTIAL
            )
            for i in range(job_domain.REQUIREMENTS_MAX_COUNT + 1)
        )
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), requirements=many)

    def test_patch_semantics(self) -> None:
        patch = job_domain.JobPatch(title="New", salary_min=1000)
        assert patch.title == "New"
        assert patch.company is None
        with pytest.raises(val.DomainValidationError):
            job_domain.JobPatch(title="  ")
        with pytest.raises(val.DomainValidationError):
            job_domain.JobPatch(salary_min=10, salary_max=5)
        with pytest.raises(val.DomainValidationError):
            job_domain.JobPatch(currency="EURO")
        with pytest.raises(val.DomainValidationError):
            job_domain.JobPatch(posted_at=datetime(2025, 1, 1))  # noqa: DTZ001
        with pytest.raises(ValueError, match="not a valid"):
            job_domain.JobLevel("wizard")

    def test_filter_validation(self) -> None:
        f = job_domain.JobFilter(level=job_domain.JobLevel.SENIOR, max_age_days=7)
        assert f.level is job_domain.JobLevel.SENIOR
        with pytest.raises(val.DomainValidationError):
            job_domain.JobFilter(max_age_days=0)
        with pytest.raises(val.DomainValidationError):
            job_domain.JobFilter(max_age_days=job_domain.MAX_AGE_DAYS + 1)
        with pytest.raises(val.DomainValidationError):
            job_domain.JobFilter(location="x" * 201)
        with pytest.raises(val.DomainValidationError):
            job_domain.JobFilter(locations=("x" * 201,))
        with pytest.raises(ValueError, match="not a valid"):
            job_domain.JobLevel("nope")
        f2 = job_domain.JobFilter(
            levels=(job_domain.JobLevel.JUNIOR, job_domain.JobLevel.MID),
            areas=(job_domain.JobArea.BACKEND,),
        )
        assert f2.levels == (job_domain.JobLevel.JUNIOR, job_domain.JobLevel.MID)
        assert f2.areas == (job_domain.JobArea.BACKEND,)

    def test_filter_blank_tag_is_unset(self) -> None:
        assert job_domain.JobFilter(tag="").tag is None
        assert job_domain.JobFilter(tag="   ").tag is None
        assert job_domain.JobFilter(tag=" Backend ").tag == "backend"
        with pytest.raises(val.DomainValidationError):
            job_domain.JobFilter(tag="Not A Slug")

    def test_filter_max_age_and_location_boundaries(self) -> None:
        assert job_domain.JobFilter(max_age_days=1).max_age_days == 1
        assert job_domain.JobFilter(max_age_days=job_domain.MAX_AGE_DAYS).max_age_days == (
            job_domain.MAX_AGE_DAYS
        )
        assert job_domain.JobFilter(location="x" * 200).location == "x" * 200
        with pytest.raises(val.DomainValidationError, match="max_age_days"):
            job_domain.JobFilter(max_age_days=-1)

    def test_filter_tag_length_bound(self) -> None:
        assert job_domain.JobFilter(tag="x" * 40).tag == "x" * 40
        with pytest.raises(val.DomainValidationError):
            job_domain.JobFilter(tag="x" * 41)

    def test_filter_enum_fields_coerce_strings(self) -> None:
        f = job_domain.JobFilter()
        object.__setattr__(f, "source", "remote")
        object.__setattr__(f, "level", "senior")
        object.__setattr__(f, "area", "backend")
        object.__setattr__(f, "sort", "posted_desc")
        object.__setattr__(f, "levels", ("junior",))
        object.__setattr__(f, "areas", ("data",))
        job_domain.JobFilter.__post_init__(f)
        assert f.source is job_domain.JobSource.REMOTE
        assert f.level is job_domain.JobLevel.SENIOR
        assert f.area is job_domain.JobArea.BACKEND
        assert f.levels == (job_domain.JobLevel.JUNIOR,)
        assert f.areas == (job_domain.JobArea.DATA,)
        assert f.sort is job_domain.JobSortOrder.POSTED_DESC

    def test_filter_locations_are_cleaned(self) -> None:
        f = job_domain.JobFilter(locations=(" Remote ", "São Paulo"))
        assert f.locations == ("Remote", "São Paulo")
        with pytest.raises(val.DomainValidationError):
            job_domain.JobFilter(locations=("  ",))

    def test_job_entity_salary_period(self) -> None:
        assert make_job(1).salary_period is job_domain.SalaryPeriod.UNKNOWN
        patched = replace(make_job(1), salary_period=job_domain.SalaryPeriod.MONTHLY)
        assert patched.salary_period is job_domain.SalaryPeriod.MONTHLY

    def test_filter_annotation_fields_defaults_and_coercion(self) -> None:
        default = job_domain.JobFilter()
        assert default.favorite_only is False
        assert default.discarded is job_domain.JobDiscardedFilter.EXCLUDE

        f = job_domain.JobFilter(
            favorite_only=True, discarded=cast(job_domain.JobDiscardedFilter, "only")
        )
        assert f.favorite_only is True
        assert f.discarded is job_domain.JobDiscardedFilter.ONLY

        restored = job_domain.JobFilter(discarded=job_domain.JobDiscardedFilter.INCLUDE)
        assert restored.discarded is job_domain.JobDiscardedFilter.INCLUDE

    def test_job_entity_annotation_defaults(self) -> None:
        job = make_job(1)
        assert job.is_favorite is False
        assert job.discarded_at is None

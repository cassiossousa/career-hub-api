"""Domain tests for ingestion types."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from job_tracker_api.domain.ingestion import (
    EMPHASIS_TERMS_MAX_COUNT,
    IngestedJob,
    IngestionRunDraft,
    IngestionRunStatus,
    IngestionUnsupportedError,
)
from job_tracker_api.domain.job_types import (
    JobArea,
    JobLevel,
    JobSource,
)
from job_tracker_api.domain.validation import DomainValidationError

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _draft() -> IngestionRunDraft:
    return IngestionRunDraft(
        source=JobSource.REMOTE,
        status=IngestionRunStatus.SUCCEEDED,
        fetched=3,
        inserted=2,
        updated=1,
        failed=0,
        error=None,
        started_at=NOW,
        finished_at=NOW,
    )


def test_ingested_job_normalizes_fields() -> None:
    job = IngestedJob(
        url="  https://example.com/j/1  ",
        title="  Backend Dev  ",
        company="Acme",
        location="Remote",
        area=JobArea.BACKEND,
        level=JobLevel.SENIOR,
    )
    assert job.url == "https://example.com/j/1"
    assert job.title == "Backend Dev"
    assert job.area is JobArea.BACKEND
    assert job.level is JobLevel.SENIOR


def test_ingested_job_rejects_negative_salary() -> None:
    with pytest.raises(DomainValidationError):
        IngestedJob(
            url="https://example.com/j/1",
            title="T",
            company="C",
            location="L",
            salary_min=-1,
        )


def test_ingested_job_rejects_naive_posted_at() -> None:
    with pytest.raises(DomainValidationError):
        IngestedJob(
            url="https://example.com/j/1",
            title="T",
            company="C",
            location="L",
            posted_at=datetime(2026, 1, 1),  # noqa: DTZ001 — naive input is the test case
        )


def test_ingested_job_rejects_empty_required_text() -> None:
    with pytest.raises(DomainValidationError):
        IngestedJob(url="https://example.com/j/1", title="", company="C", location="L")


def test_ingested_job_rejects_non_slug_tags() -> None:
    with pytest.raises(DomainValidationError):
        IngestedJob(
            url="https://example.com/j/1",
            title="T",
            company="C",
            location="L",
            tags=("Not A Slug",),
        )


def test_ingested_job_normalizes_tags() -> None:
    job = IngestedJob(
        url="https://example.com/j/1",
        title="T",
        company="C",
        location="L",
        tags=("Python", "django", "python"),
    )
    assert job.tags == ("django", "python")


def test_ingested_job_cleans_emphasized_terms() -> None:
    job = IngestedJob(
        url="https://example.com/j/1",
        title="T",
        company="C",
        location="L",
        emphasized=("  Kubernetes  ", "kubernetes", "", "x" * 200),
    )
    assert job.emphasized == ("Kubernetes",)


def test_ingested_job_caps_emphasized_terms() -> None:
    job = IngestedJob(
        url="https://example.com/j/1",
        title="T",
        company="C",
        location="L",
        emphasized=tuple(f"term{i}" for i in range(EMPHASIS_TERMS_MAX_COUNT + 10)),
    )
    assert len(job.emphasized) == EMPHASIS_TERMS_MAX_COUNT


def test_run_draft_rejects_negative_counts() -> None:
    with pytest.raises(DomainValidationError):
        replace(_draft(), fetched=-1)


def test_run_draft_rejects_naive_timestamps() -> None:
    with pytest.raises(DomainValidationError):
        (replace(_draft(), started_at=datetime(2026, 1, 1)),)  # noqa: DTZ001


def test_unsupported_error_is_lookup_error() -> None:
    assert issubclass(IngestionUnsupportedError, LookupError)


def test_ingested_job_validates_new_optional_fields() -> None:
    job = IngestedJob(
        url="https://example.com/j/1",
        title="T",
        company="C",
        location="L",
        currency="usd",
        contract_type="  CLT  ",
        source_score=42.5,
    )
    assert job.currency == "USD"
    assert job.contract_type == "CLT"
    assert job.source_score == 42.5


def test_ingested_job_rejects_bad_currency_contract_and_score() -> None:
    job = IngestedJob(url="https://example.com/j/1", title="T", company="C", location="L")
    with pytest.raises(DomainValidationError):
        replace(job, currency="US")
    with pytest.raises(DomainValidationError):
        replace(job, source_score=-1.0)
    with pytest.raises(DomainValidationError):
        replace(job, source_score=float("nan"))

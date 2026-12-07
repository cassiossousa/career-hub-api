"""Salary benchmark response schemas (runtime-computed, never persisted)."""

from __future__ import annotations

from datetime import datetime

from job_tracker_api.api.schemas.common import ApiModel
from job_tracker_api.domain.job_types import JobArea, JobLevel, JobSource, SalaryPeriod


class SalarySampleSourceSchema(ApiModel):
    source: JobSource
    count: int


class SalaryBenchmarkStatsSchema(ApiModel):
    # Mirrors domain.salary_benchmark.SalaryBenchmarkStats; the API
    # boundary forbids sharing the domain type.
    # pylint: disable=duplicate-code
    sample_size: int
    currency: str
    period: SalaryPeriod
    p25_min: int
    p50_mid: int
    p75_max: int
    observed_min: int
    observed_max: int
    mean_mid: float
    sources: tuple[SalarySampleSourceSchema, ...]
    newest_posted_at: datetime | None
    oldest_posted_at: datetime | None


class SalaryBenchmarkResponse(ApiModel):
    # Mirrors domain.salary_benchmark.SalaryBenchmark; the API boundary
    # forbids sharing the domain type.
    # pylint: disable=duplicate-code
    job_id: int | None
    job_title: str
    job_company: str
    job_area: JobArea
    job_level: JobLevel
    job_location: str
    job_remote: bool
    job_currency: str | None
    job_salary_min: int | None
    job_salary_max: int | None
    job_salary_period: SalaryPeriod
    suggested_min: int | None
    suggested_max: int | None
    suggested_mid: int | None
    suggested_currency: str
    suggested_period: SalaryPeriod
    confidence_tier: str
    rationale: str
    stats: SalaryBenchmarkStatsSchema | None
    generated_at: datetime

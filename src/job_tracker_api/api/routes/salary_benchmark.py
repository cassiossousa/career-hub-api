"""Salary benchmark endpoints: runtime percentiles, never persisted."""

from __future__ import annotations

from typing import Annotated, NamedTuple

from fastapi import APIRouter, Depends, Path, Query

from job_tracker_api.api.dependencies import get_salary_benchmark_service, require_api_key
from job_tracker_api.api.schemas import SalaryBenchmarkResponse, error_response_docs
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    ApplicationId,
    JobId,
)
from job_tracker_api.services.salary_benchmark import (
    DEFAULT_MAX_AGE_DAYS,
    SalaryBenchmarkService,
)

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

SalaryBenchmarkServiceDep = Annotated[SalaryBenchmarkService, Depends(get_salary_benchmark_service)]
JobIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
ApplicationIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
MaxAgeDaysQuery = Annotated[int, Query(ge=1, le=3650)]
CurrencyQuery = Annotated[str | None, Query(min_length=3, max_length=3, pattern="^[A-Za-z]{3}$")]
PeriodQuery = Annotated[SalaryPeriod | None, Query()]


class SalaryBenchmarkQuery(NamedTuple):
    """Optional benchmark tuning params, flattened into the query string."""

    max_age_days: int
    currency: str | None
    period: SalaryPeriod | None


def salary_benchmark_query(
    max_age_days: MaxAgeDaysQuery = DEFAULT_MAX_AGE_DAYS,
    currency: CurrencyQuery = None,
    period: PeriodQuery = None,
) -> SalaryBenchmarkQuery:
    return SalaryBenchmarkQuery(max_age_days, currency, period)


SalaryBenchmarkQueryDep = Annotated[SalaryBenchmarkQuery, Depends(salary_benchmark_query)]


@router.get(
    "/api/jobs/{job_id:int}/salary-benchmark",
    response_model=SalaryBenchmarkResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def job_salary_benchmark(
    job_id: JobIdPath,
    service: SalaryBenchmarkServiceDep,
    query: SalaryBenchmarkQueryDep,
) -> SalaryBenchmarkResponse:
    result = service.benchmark_job(
        JobId(job_id),
        max_age_days=query.max_age_days,
        currency=query.currency,
        period=query.period,
    )
    return SalaryBenchmarkResponse.model_validate(result)


@router.get(
    "/api/applications/{application_id:int}/salary-benchmark",
    response_model=SalaryBenchmarkResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def application_salary_benchmark(
    application_id: ApplicationIdPath,
    service: SalaryBenchmarkServiceDep,
    query: SalaryBenchmarkQueryDep,
) -> SalaryBenchmarkResponse:
    result = service.benchmark_application(
        ApplicationId(application_id),
        max_age_days=query.max_age_days,
        currency=query.currency,
        period=query.period,
    )
    return SalaryBenchmarkResponse.model_validate(result)

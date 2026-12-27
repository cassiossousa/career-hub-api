"""Salary benchmark service: runtime percentiles over disclosed salaries.

Mirrors ``services.matching``: thin orchestration over repository protocols;
all statistics live in ``domain.salary_benchmark`` and unit conversion in
``domain.salary_norm``. Results are computed per request, never persisted.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from job_tracker_api.domain.application_jobs import resolve_application_job
from job_tracker_api.domain.applications import ApplicationRepository
from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.domain.jobs import Job, JobRepository
from job_tracker_api.domain.profile_facts import FactCategory, ProfileFact
from job_tracker_api.domain.salary_benchmark import (
    SalaryBenchmark,
    SalaryBenchmarkStats,
    benchmark_stats,
    classify_salary_confidence,
    location_bucket,
    pick_peer_group,
)
from job_tracker_api.domain.salary_norm import (
    FxRateProvider,
    format_salary_expectation,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    JobId,
    JobNotFoundError,
)

__all__ = ["SalaryBenchmarkService", "SalaryExpectationResolution"]

DEFAULT_MAX_AGE_DAYS = 365
MAX_CANDIDATE_SCAN = 500


@dataclass(frozen=True, slots=True)
class SalaryExpectationResolution:
    """Resolved value for the ``salary_expectation`` apply slot."""

    value: str
    source: str  # "fact" | "job" | "benchmark"
    confidence: float
    benchmark: SalaryBenchmark | None


class SalaryBenchmarkService:
    """Computes salary benchmarks across currencies and pay periods."""

    def __init__(
        self,
        jobs: JobRepository,
        applications: ApplicationRepository,
        fx: FxRateProvider | None = None,
    ) -> None:
        self._jobs = jobs
        self._applications = applications
        self._fx = fx

    def benchmark_job(
        self,
        job_id: JobId,
        *,
        max_age_days: int = DEFAULT_MAX_AGE_DAYS,
        currency: str | None = None,
        period: SalaryPeriod | None = None,
    ) -> SalaryBenchmark:
        job = self._jobs.get(job_id)
        if job is None:
            raise JobNotFoundError(f"job {job_id} not found")
        target_currency, target_period = self._target_currency_period(job, currency, period)
        candidates = self._jobs.list_salary_candidates(
            max_age_days=max_age_days, limit=MAX_CANDIDATE_SCAN
        )
        peers, scope = pick_peer_group(job, candidates)
        fx_rates = self._fx_rates(peers, target_currency)
        stats = benchmark_stats(
            peers, currency=target_currency, period=target_period, fx_rates=fx_rates
        )
        tier = classify_salary_confidence(stats.sample_size if stats else 0)
        return SalaryBenchmark(
            job_id=job.id,
            job_title=job.title,
            job_company=job.company,
            job_area=job.area,
            job_level=job.level,
            job_location=job.location,
            job_remote=job.remote,
            job_currency=job.currency,
            job_salary_min=job.salary_min,
            job_salary_max=job.salary_max,
            job_salary_period=job.salary_period,
            suggested_min=stats.p25_min if stats else None,
            suggested_max=stats.p75_max if stats else None,
            suggested_mid=stats.p50_mid if stats else None,
            suggested_currency=target_currency,
            suggested_period=target_period,
            confidence_tier=tier,
            rationale=self._rationale(scope, stats),
            stats=stats,
            generated_at=datetime.now(UTC),
        )

    def benchmark_application(
        self,
        application_id: ApplicationId,
        *,
        max_age_days: int = DEFAULT_MAX_AGE_DAYS,
        currency: str | None = None,
        period: SalaryPeriod | None = None,
    ) -> SalaryBenchmark:
        _, job = resolve_application_job(self._applications, self._jobs, application_id)
        return self.benchmark_job(
            job.id, max_age_days=max_age_days, currency=currency, period=period
        )

    def resolve_salary_expectation(
        self, *, job: Job, facts: Sequence[ProfileFact]
    ) -> SalaryExpectationResolution:
        """Priority: job's disclosed range -> benchmark P50 -> explicit fact."""
        benchmark = self.benchmark_job(job.id)
        if job.salary_min is not None and job.salary_max is not None:
            low = format_salary_expectation(
                job.salary_min, currency=job.currency, period=job.salary_period
            )
            high = format_salary_expectation(
                job.salary_max, currency=job.currency, period=job.salary_period
            )
            value = f"{low} - {high}"
            return SalaryExpectationResolution(value, "job", 0.95, benchmark)
        if benchmark.suggested_mid is not None:
            value = format_salary_expectation(
                benchmark.suggested_mid,
                currency=benchmark.suggested_currency,
                period=benchmark.suggested_period,
                style="plain",
            )
            return SalaryExpectationResolution(value, "benchmark", 0.85, benchmark)
        fact = _salary_fact(facts, currency=_target_currency(job, None))
        if fact is not None:
            return SalaryExpectationResolution(fact.value, "fact", 1.0, benchmark)
        return SalaryExpectationResolution("", "none", 0.0, benchmark)

    @staticmethod
    def _target_currency_period(
        job: Job, currency: str | None, period: SalaryPeriod | None
    ) -> tuple[str, SalaryPeriod]:
        """Benchmark units: explicit params win, else infer from the job.

        A disclosed salary pins both; otherwise Brazilian locations default
        to BRL monthly (CLT convention) and everything else to USD annual.
        """
        target_currency = _target_currency(job, currency)
        return target_currency, _target_period(job, target_currency, period)

    def _fx_rates(self, peers: list[Job], target_currency: str) -> dict[str, float]:
        """FX multipliers (target units per source unit) for peer currencies."""
        if self._fx is None:
            return {}
        rates: dict[str, float] = {}
        for peer in peers:
            code = peer.currency.upper()
            if code == target_currency or code in rates:
                continue
            rate = self._fx.rate(code, target_currency)
            if rate is not None:
                rates[code] = rate
        return rates

    @staticmethod
    def _rationale(scope: str, stats: SalaryBenchmarkStats | None) -> str:
        if stats is None or stats.sample_size == 0:
            return "No salary-disclosed peer postings matched this role in the window."
        return (
            f"Based on {stats.sample_size} disclosed salary midpoint(s) "
            f"normalized to {stats.currency} {stats.period.value} ({scope} scope)."
        )


def _target_currency(job: Job, currency: str | None) -> str:
    """Explicit param wins; disclosed salary currency next; geo default last."""
    explicit = (currency or "").upper()
    if explicit:
        return explicit
    if job.salary_min is not None or job.salary_max is not None:
        return job.currency
    return "BRL" if location_bucket(job.location) == "br" else "USD"


def _target_period(job: Job, currency: str, period: SalaryPeriod | None) -> SalaryPeriod:
    """Explicit param wins; job cadence next; currency convention last."""
    if period is not None:
        return period
    if job.salary_period != SalaryPeriod.UNKNOWN:
        return job.salary_period
    return SalaryPeriod.MONTHLY if currency == "BRL" else SalaryPeriod.ANNUAL


def _fact_currency_suffix(key: str) -> str | None:
    """Trailing ``_<ccy>`` segment of a fact key (``salary_expectation_usd``)."""
    tail = key.rsplit("_", 1)
    if len(tail) == 2 and len(tail[1]) == 3 and tail[1].isalpha():
        return tail[1].casefold()
    return None


def _salary_candidates(facts: Sequence[ProfileFact]) -> list[ProfileFact]:
    return [
        fact
        for fact in facts
        if fact.category == FactCategory.COMPENSATION and "salary" in fact.key.casefold()
    ]


def _salary_fact(facts: Sequence[ProfileFact], *, currency: str) -> ProfileFact | None:
    """Explicit compensation facts are the last resort.

    A ``_<ccy>`` key suffix selects the locale default for the job's target
    currency (``salary_expectation_usd`` vs ``salary_expectation_brl``);
    keys without a currency suffix (``salary_expectation``, ``salary``)
    are the generic fallback for every currency.
    """
    target = currency.casefold()
    fallback: ProfileFact | None = None
    for fact in _salary_candidates(facts):
        suffix = _fact_currency_suffix(fact.key)
        if suffix == target:
            return fact
        if suffix is None and fallback is None:
            fallback = fact
    return fallback

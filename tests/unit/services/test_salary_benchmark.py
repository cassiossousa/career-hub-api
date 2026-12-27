"""SalaryBenchmarkService: peer stats, currency/period normalization, priority."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

import pytest

from job_tracker_api.domain.applications import (
    ApplicationDraft,
    ApplicationNotFoundError,
    ApplicationStatus,
)
from job_tracker_api.domain.job_types import JobSource, SalaryPeriod
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.profile_facts import (
    FactCategory,
    FactSensitivity,
    ProfileFact,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    JobId,
    JobNotFoundError,
    PortfolioId,
)
from job_tracker_api.services.salary_benchmark import SalaryBenchmarkService
from tests.support.fakes import (
    FakeApplicationRepository,
    FakeJobRepository,
    job,
)

NOW = datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class _JobSpec:
    """Job overrides; defaults mirror a junior BRL backend posting."""

    currency: str = "BRL"
    period: SalaryPeriod = SalaryPeriod.MONTHLY
    source: JobSource = JobSource.MANUAL
    posted_at: datetime | None = NOW


def _job(job_id: int, low: int | None, high: int | None, spec: _JobSpec = _JobSpec()) -> Job:
    return replace(
        job(job_id),
        salary_min=low,
        salary_max=high,
        currency=spec.currency,
        salary_period=spec.period,
        source=spec.source,
        posted_at=spec.posted_at,
    )


class _Fx:
    """Deterministic FX stub: USD -> BRL at 5.0."""

    def rate(self, from_currency: str, to_currency: str) -> float | None:
        if from_currency == "USD" and to_currency == "BRL":
            return 5.0
        if from_currency == to_currency:
            return 1.0
        return None


def _service(jobs: list[Job], fx: _Fx | None = None) -> SalaryBenchmarkService:
    return SalaryBenchmarkService(FakeJobRepository(jobs), FakeApplicationRepository(), fx=fx)


def _fact(key: str, value: str) -> ProfileFact:
    return ProfileFact(
        id=1,
        key=key,
        category=FactCategory.COMPENSATION,
        value=value,
        sensitivity=FactSensitivity.NORMAL,
        created_at=NOW,
        updated_at=NOW,
    )


class TestBenchmarkJob:
    def test_raises_for_missing_job(self) -> None:
        with pytest.raises(JobNotFoundError):
            _service([]).benchmark_job(JobId(999))

    def test_empty_sample_is_honest(self) -> None:
        service = _service([_job(1, None, None)])
        result = service.benchmark_job(JobId(1))
        assert result.confidence_tier == "none"
        assert result.stats is None
        assert result.suggested_mid is None

    def test_percentiles_over_peers(self) -> None:
        target = _job(1, None, None)
        peers = [
            _job(i, 1000 * i, 1000 * i, _JobSpec(source=JobSource.GREENHOUSE)) for i in range(2, 12)
        ]
        service = _service([target, *peers])
        result = service.benchmark_job(JobId(1))
        assert result.stats is not None
        assert result.stats.sample_size == 10
        assert result.confidence_tier == "high"
        assert result.suggested_currency == "BRL"
        assert result.suggested_period is SalaryPeriod.MONTHLY
        assert result.suggested_mid == result.stats.p50_mid

    def test_target_excluded_from_sample(self) -> None:
        service = _service([_job(1, 100, 100)])
        result = service.benchmark_job(JobId(1))
        assert result.stats is None

    def test_cross_currency_conversion(self) -> None:
        target = _job(1, None, None)
        usd_peer = _job(
            2,
            2000,
            4000,
            _JobSpec(currency="USD", period=SalaryPeriod.ANNUAL, source=JobSource.LEVER),
        )
        service = _service([target, usd_peer], fx=_Fx())
        result = service.benchmark_job(JobId(1), period=SalaryPeriod.ANNUAL)
        assert result.stats is not None
        # USD annual mid 3000 * 5.0 = BRL 15000 annual
        assert result.stats.p50_mid == 15000
        assert result.stats.currency == "BRL"

    def test_missing_fx_excludes_peer(self) -> None:
        target = _job(1, None, None)
        usd_peer = _job(2, 2000, 4000, _JobSpec(currency="USD", period=SalaryPeriod.ANNUAL))
        service = _service([target, usd_peer])  # no fx provider
        result = service.benchmark_job(JobId(1), period=SalaryPeriod.ANNUAL)
        assert result.stats is None

    def test_explicit_currency_and_period_params(self) -> None:
        target = _job(1, None, None)
        peer = _job(2, 1000, 3000)
        service = _service([target, peer], fx=_Fx())
        result = service.benchmark_job(JobId(1), currency="USD", period=SalaryPeriod.ANNUAL)
        assert result.suggested_currency == "USD"
        assert result.suggested_period is SalaryPeriod.ANNUAL
        # BRL monthly mid 2000 -> annual 24000 BRL; BRL->USD has no stub rate.
        assert result.stats is None

    def test_stale_postings_excluded(self) -> None:
        target = _job(1, None, None)
        old = _job(2, 1000, 3000, _JobSpec(posted_at=NOW - timedelta(days=400)))
        service = _service([target, old])
        result = service.benchmark_job(JobId(1), max_age_days=365)
        assert result.stats is None


class TestBenchmarkApplication:
    def test_missing_application_raises(self) -> None:
        with pytest.raises(ApplicationNotFoundError):
            _service([]).benchmark_application(ApplicationId(42))

    def test_resolves_via_application_job(self) -> None:
        target = _job(7, None, None)
        peer = _job(2, 1000, 3000)
        apps = FakeApplicationRepository()
        created = apps.add(
            ApplicationDraft(job_id=JobId(7), status=ApplicationStatus.SAVED),
            PortfolioId(1),
        )
        service = SalaryBenchmarkService(FakeJobRepository([target, peer]), apps)
        result = service.benchmark_application(created.id)
        assert result.job_id == JobId(7)
        assert result.stats is not None
        assert result.stats.sample_size == 1


class TestResolveSalaryExpectation:
    """Role-derived sources win; the personal preference fact is the last
    resort before giving up."""

    def test_job_range_beats_fact(self) -> None:
        target = _job(1, 5000, 8000)
        service = _service([target])
        facts = (_fact("salary_expectation", "R$ 9.000"),)
        resolution = service.resolve_salary_expectation(job=target, facts=facts)
        assert resolution.source == "job"
        assert "5.000" in resolution.value
        assert "8.000" in resolution.value

    def test_benchmark_beats_fact(self) -> None:
        target = _job(1, None, None)
        peers = [_job(i, 1000, 3000) for i in range(2, 6)]
        service = _service([target, *peers])
        facts = (_fact("salary_expectation", "R$ 9.000"),)
        resolution = service.resolve_salary_expectation(job=target, facts=facts)
        assert resolution.source == "benchmark"
        assert resolution.value.isdigit()

    def test_fact_wins_without_role_data(self) -> None:
        target = _job(1, None, None)
        service = _service([target])
        facts = (_fact("salary_expectation", "R$ 9.000"),)
        resolution = service.resolve_salary_expectation(job=target, facts=facts)
        assert resolution.value == "R$ 9.000"
        assert resolution.source == "fact"

    def test_fact_with_salary_key_wins_without_role_data(self) -> None:
        target = _job(1, None, None)
        service = _service([target])
        facts = (_fact("salary", "9000"),)
        resolution = service.resolve_salary_expectation(job=target, facts=facts)
        assert resolution.value == "9000"
        assert resolution.source == "fact"

    def test_currency_suffixed_fact_matches_us_job(self) -> None:
        target = replace(_job(1, None, None), location="United States")
        service = _service([target])
        facts = (
            _fact("salary_expectation", "R$ 15.000"),
            _fact("salary_expectation_usd", "US$ 60.000"),
        )
        resolution = service.resolve_salary_expectation(job=target, facts=facts)
        assert resolution.value == "US$ 60.000"
        assert resolution.source == "fact"

    def test_generic_fact_serves_br_job_despite_usd_sibling(self) -> None:
        target = _job(1, None, None)  # Salvador -> BRL
        service = _service([target])
        facts = (
            _fact("salary_expectation", "R$ 15.000"),
            _fact("salary_expectation_usd", "US$ 60.000"),
        )
        resolution = service.resolve_salary_expectation(job=target, facts=facts)
        assert resolution.value == "R$ 15.000"
        assert resolution.source == "fact"

    def test_currency_suffixed_fact_ignored_for_other_currency(self) -> None:
        target = _job(1, None, None)  # Salvador -> BRL; only a USD fact exists
        service = _service([target])
        facts = (_fact("salary_expectation_usd", "US$ 60.000"),)
        resolution = service.resolve_salary_expectation(job=target, facts=facts)
        assert resolution.source == "none"

    def test_job_range_without_fact(self) -> None:
        target = _job(1, 5000, 8000)
        service = _service([target])
        resolution = service.resolve_salary_expectation(job=target, facts=())
        assert resolution.source == "job"
        assert "5.000" in resolution.value
        assert "8.000" in resolution.value

    def test_benchmark_fallback(self) -> None:
        target = _job(1, None, None)
        peers = [_job(i, 1000, 3000) for i in range(2, 6)]
        service = _service([target, *peers])
        resolution = service.resolve_salary_expectation(job=target, facts=())
        assert resolution.source == "benchmark"
        assert resolution.value.isdigit()

    def test_none_when_nothing(self) -> None:
        target = _job(1, None, None)
        service = _service([target])
        resolution = service.resolve_salary_expectation(job=target, facts=())
        assert resolution.source == "none"
        assert resolution.value == ""

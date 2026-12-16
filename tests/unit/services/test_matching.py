"""MatchService baseline resolution: resume > portfolio, locale selection."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.applications import (
    ApplicationDraft,
    ApplicationNotFoundError,
)
from job_tracker_api.domain.matching import MatchAlgorithm, MatchBaselineKind
from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ExperienceEntry,
    Portfolio,
    PortfolioContent,
    PortfolioFilters,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    DomainValidationError,
    JobId,
    JobNotFoundError,
    PortfolioId,
    PortfolioNotFoundError,
)
from job_tracker_api.services.matching import MatchService, RankJobsOptions
from tests.support.fakes import (
    FakeApplicationRepository,
    FakeJobRepository,
    FakePortfolioRepository,
    FakeResumeRepository,
    job,
    job_draft,
    portfolio,
    portfolio_content,
    resume_content,
)
from tests.support.fakes.builders import NOW


def _service(
    *,
    with_portfolio: bool = True,
    portfolio_obj: Portfolio | None = None,
) -> tuple[
    MatchService,
    FakeJobRepository,
    FakePortfolioRepository,
    FakeResumeRepository,
    FakeApplicationRepository,
]:
    jobs = FakeJobRepository([job(1)])
    portfolio_repo = FakePortfolioRepository(
        portfolio_obj if portfolio_obj is not None else (portfolio() if with_portfolio else None)
    )
    resumes = FakeResumeRepository()
    apps = FakeApplicationRepository()
    return MatchService(jobs, portfolio_repo, resumes, apps), jobs, portfolio_repo, resumes, apps


def _two_locale_portfolio() -> Portfolio:
    base = portfolio()
    pt_doc = PortfolioContent(
        basics=base.documents["en"].basics,
        experience=(
            ExperienceEntry(
                company="Acme",
                role="Job specialist",
                location=None,
                start="2023-01",
                end=None,
                bullets=(ExperienceBullet(text="Handles job queues daily"),),
            ),
        ),
    )
    return Portfolio(
        id=PortfolioId(1),
        filters=PortfolioFilters(),
        documents={"en": portfolio_content(), "pt-BR": pt_doc},
        created_at=NOW,
        updated_at=NOW,
    )


class TestMatchJob:
    def test_portfolio_baseline_single_locale(self) -> None:
        service, *_ = _service()
        result = service.match_job(JobId(1))
        assert result.baseline.kind is MatchBaselineKind.PORTFOLIO
        assert result.baseline.locale == "en"
        assert result.algorithm is MatchAlgorithm.HYBRID

    def test_best_of_locales_picks_max(self) -> None:
        service, *_ = _service(portfolio_obj=_two_locale_portfolio())
        result = service.match_job(JobId(1))
        assert result.baseline.kind is MatchBaselineKind.PORTFOLIO
        assert result.baseline.locale == "pt-BR"

    def test_explicit_locale(self) -> None:
        service, *_ = _service(portfolio_obj=_two_locale_portfolio())
        result = service.match_job(JobId(1), locale="pt-BR")
        assert result.baseline.locale == "pt-BR"

    def test_unknown_locale_rejected(self) -> None:
        service, *_ = _service()
        with pytest.raises(DomainValidationError):
            service.match_job(JobId(1), locale="fr")

    def test_missing_job_404(self) -> None:
        service, *_ = _service()
        with pytest.raises(JobNotFoundError):
            service.match_job(JobId(999))

    def test_missing_portfolio(self) -> None:
        service, *_ = _service(with_portfolio=False)
        with pytest.raises(PortfolioNotFoundError):
            service.match_job(JobId(1))

    def test_application_resume_wins_over_portfolio(self) -> None:
        service, _, _, resumes, apps = _service()
        app = apps.add(ApplicationDraft(job_id=JobId(1)), PortfolioId(1))
        resumes.upsert_for_application(app.id, resume_content(), submitted=False)
        result = service.match_job(JobId(1), application_id=app.id)
        assert result.baseline.kind is MatchBaselineKind.RESUME
        assert result.baseline.application_id == int(app.id)
        assert result.baseline.locale == "en"

    def test_application_without_resume_falls_back_to_portfolio(self) -> None:
        service, _, _, _, apps = _service()
        app = apps.add(ApplicationDraft(job_id=JobId(1)), PortfolioId(1))
        result = service.match_job(JobId(1), application_id=app.id)
        assert result.baseline.kind is MatchBaselineKind.PORTFOLIO

    def test_unknown_application_404(self) -> None:
        service, *_ = _service()
        with pytest.raises(ApplicationNotFoundError):
            service.match_job(JobId(1), application_id=ApplicationId(999))

    def test_match_application_endpoint_logic(self) -> None:
        service, _, _, resumes, apps = _service()
        app = apps.add(ApplicationDraft(job_id=JobId(1)), PortfolioId(1))
        resumes.upsert_for_application(app.id, resume_content(), submitted=False)
        result = service.match_application(app.id, algorithm=MatchAlgorithm.KEYWORD)
        assert result.algorithm is MatchAlgorithm.KEYWORD
        assert result.baseline.kind is MatchBaselineKind.RESUME

    def test_match_application_missing_404(self) -> None:
        service, *_ = _service()
        with pytest.raises(ApplicationNotFoundError):
            service.match_application(ApplicationId(999))

    def test_match_inline(self) -> None:
        service, *_ = _service(with_portfolio=False)
        result = service.match_inline(job_draft(), resume_content())
        assert result.baseline.kind is MatchBaselineKind.RESUME
        assert result.baseline.locale == "en"
        assert 0 <= result.score <= 100


class TestRankJobs:
    def _rank_service(self) -> tuple[MatchService, FakeJobRepository]:
        jobs = FakeJobRepository([job(1), job(2), job(3)])
        service = MatchService(
            jobs,
            FakePortfolioRepository(portfolio()),
            FakeResumeRepository(),
            FakeApplicationRepository(),
        )
        return service, jobs

    def test_ranks_best_first_and_skips_missing(self) -> None:
        service, _ = self._rank_service()
        results = service.rank_jobs((JobId(3), JobId(1), JobId(999), JobId(2)))
        assert {item.job_id for item in results} == {JobId(1), JobId(2), JobId(3)}
        keys = [(-item.result.score, int(item.job_id)) for item in results]
        assert keys == sorted(keys)

    def test_dedupes_ids_and_is_deterministic(self) -> None:
        service, _ = self._rank_service()
        first = service.rank_jobs((JobId(2), JobId(1), JobId(2)))
        second = service.rank_jobs((JobId(1), JobId(2)))
        assert [item.job_id for item in first] == [item.job_id for item in second]
        assert len(first) == 2

    def test_empty_input_returns_empty(self) -> None:
        service, _ = self._rank_service()
        assert service.rank_jobs(()) == []

    def test_over_limit_rejected(self) -> None:
        service, _ = self._rank_service()
        with pytest.raises(DomainValidationError, match="at most"):
            service.rank_jobs(tuple(JobId(i) for i in range(1, 202)))

    def test_fresher_posting_ranks_first_on_equal_score(self) -> None:
        from dataclasses import replace
        from datetime import timedelta

        fresh = replace(job(2), posted_at=NOW + timedelta(days=1), title="Senior Python")
        stale = replace(job(1), posted_at=NOW - timedelta(days=60), title="Senior Python")
        jobs = FakeJobRepository([stale, fresh])
        service = MatchService(
            jobs,
            FakePortfolioRepository(portfolio()),
            FakeResumeRepository(),
            FakeApplicationRepository(),
        )
        results = service.rank_jobs((JobId(1), JobId(2)), options=RankJobsOptions(as_of=NOW))
        scores = {item.job_id: item.result.score for item in results}
        assert scores[JobId(1)] == scores[JobId(2)]
        assert results[0].job_id == JobId(2)

    def test_recency_bonus_is_bounded_and_expires(self) -> None:
        from dataclasses import replace
        from datetime import timedelta

        ancient = replace(job(1), posted_at=NOW - timedelta(days=3650), title="Senior Python")
        yesterday = replace(job(2), posted_at=NOW - timedelta(days=1), title="Senior Python")
        jobs = FakeJobRepository([ancient, yesterday])
        service = MatchService(
            jobs,
            FakePortfolioRepository(portfolio()),
            FakeResumeRepository(),
            FakeApplicationRepository(),
        )
        results = service.rank_jobs((JobId(1), JobId(2)), options=RankJobsOptions(as_of=NOW))
        assert results[0].job_id == JobId(2)

    def test_application_resume_baseline_for_whole_batch(self) -> None:
        service, jobs = self._rank_service()
        apps = FakeApplicationRepository()
        resumes = FakeResumeRepository()
        service = MatchService(
            jobs,
            FakePortfolioRepository(portfolio()),
            resumes,
            apps,
        )
        app = apps.add(ApplicationDraft(job_id=JobId(1)), PortfolioId(1))
        resumes.upsert_for_application(app.id, resume_content(), submitted=False)
        results = service.rank_jobs(
            (JobId(1), JobId(2)), options=RankJobsOptions(application_id=app.id)
        )
        assert len(results) == 2
        for item in results:
            assert item.result.baseline.kind is MatchBaselineKind.RESUME

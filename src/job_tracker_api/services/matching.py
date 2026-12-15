"""Match service: runtime scoring of jobs against resume/portfolio documents.

Scores are never persisted — every call recomputes deterministically via
``domain.matching.score_match``. See ``.agents/context/0015-runtime-match-scoring.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from job_tracker_api.domain.application_jobs import resolve_application_job
from job_tracker_api.domain.applications import ApplicationNotFoundError, ApplicationRepository
from job_tracker_api.domain.job_documents import JobDraft
from job_tracker_api.domain.jobs import Job, JobRepository
from job_tracker_api.domain.matching import (
    DEFAULT_MATCH_ALGORITHM,
    MAX_RANK_JOB_IDS,
    MatchAlgorithm,
    MatchBaseline,
    MatchBaselineKind,
    MatchResult,
    RankedMatchResult,
    score_match,
)
from job_tracker_api.domain.matching_recency import recency_bonus
from job_tracker_api.domain.portfolio import Portfolio, PortfolioRepository
from job_tracker_api.domain.resumes import ResumeContent, ResumeRepository
from job_tracker_api.domain.validation import (
    ApplicationId,
    DomainValidationError,
    JobId,
    JobNotFoundError,
    PortfolioNotFoundError,
    clean_locale,
)


class MatchService:
    """Resolves the candidate baseline, then scores deterministically."""

    def __init__(
        self,
        jobs: JobRepository,
        portfolio: PortfolioRepository,
        resumes: ResumeRepository,
        applications: ApplicationRepository,
    ) -> None:
        self._jobs = jobs
        self._portfolio = portfolio
        self._resumes = resumes
        self._applications = applications

    def match_job(
        self,
        job_id: JobId,
        *,
        algorithm: MatchAlgorithm = DEFAULT_MATCH_ALGORITHM,
        application_id: ApplicationId | None = None,
        locale: str | None = None,
    ) -> MatchResult:
        job = self._jobs.get(job_id)
        if job is None:
            raise JobNotFoundError(f"job {job_id} not found")
        return self._score_job(
            job, algorithm=algorithm, application_id=application_id, locale=locale
        )

    def match_application(
        self,
        application_id: ApplicationId,
        *,
        algorithm: MatchAlgorithm = DEFAULT_MATCH_ALGORITHM,
        locale: str | None = None,
    ) -> MatchResult:
        _, job = resolve_application_job(self._applications, self._jobs, application_id)
        return self._score_job(
            job, algorithm=algorithm, application_id=application_id, locale=locale
        )

    def rank_jobs(
        self,
        job_ids: tuple[JobId, ...],
        *,
        options: RankJobsOptions | None = None,
    ) -> list[RankedMatchResult]:
        """Score many jobs against one resolved baseline, best first.

        The baseline (application resume or best portfolio locale) is
        resolved once for the whole batch; missing jobs are skipped and the
        result is sorted by score desc, then job id asc for determinism.
        A bounded posting-recency bonus (``matching_recency``) nudges the
        ordering toward fresher listings without touching ``result.score``.
        """
        opts = options or RankJobsOptions()
        unique_ids = tuple(dict.fromkeys(job_ids))
        if len(unique_ids) > MAX_RANK_JOB_IDS:
            raise DomainValidationError(f"jobIds must have at most {MAX_RANK_JOB_IDS} entries")
        jobs = self._jobs.get_many(unique_ids)
        resolved = self._resolve_baseline(opts.application_id, opts.locale)
        portfolio = None if resolved.resume is not None else self._require_portfolio()
        now = opts.as_of if opts.as_of is not None else datetime.now(UTC)
        results = [
            RankedMatchResult(
                job_id=job_id,
                result=self._score_resolved(job, resolved, opts.algorithm, portfolio=portfolio),
            )
            for job_id in unique_ids
            if (job := jobs.get(job_id)) is not None
        ]
        results.sort(
            key=lambda item: (
                -(item.result.score + recency_bonus(jobs[item.job_id].posted_at, now)),
                int(item.job_id),
            )
        )
        return results

    def match_inline(
        self,
        job: JobDraft,
        resume: ResumeContent,
        *,
        algorithm: MatchAlgorithm = DEFAULT_MATCH_ALGORITHM,
    ) -> MatchResult:
        """Score an arbitrary job draft against an arbitrary resume document."""
        return score_match(
            job,
            resume,
            algorithm,
            MatchBaseline(kind=MatchBaselineKind.RESUME, locale=resume.locale),
        )

    def _score_job(
        self,
        job: Job,
        *,
        algorithm: MatchAlgorithm,
        application_id: ApplicationId | None,
        locale: str | None,
    ) -> MatchResult:
        resolved = self._resolve_baseline(application_id, locale)
        return self._score_resolved(job, resolved, algorithm)

    def _score_resolved(
        self,
        job: Job,
        resolved: _ResolvedBaseline,
        algorithm: MatchAlgorithm,
        *,
        portfolio: Portfolio | None = None,
    ) -> MatchResult:
        if resolved.resume is not None:
            return score_match(job, resolved.resume, algorithm, resolved.info)
        if portfolio is None:
            portfolio = self._require_portfolio()
        if resolved.info.locale is not None:
            document = portfolio.documents.get(resolved.info.locale)
            if document is None:
                raise DomainValidationError(
                    f"portfolio has no document for locale {resolved.info.locale}"
                )
            return score_match(job, document, algorithm, resolved.info)
        return self._best_portfolio_locale(job, portfolio, algorithm)

    def _resolve_baseline(
        self, application_id: ApplicationId | None, locale: str | None
    ) -> _ResolvedBaseline:
        if application_id is not None:
            application = self._applications.get(application_id)
            if application is None:
                raise ApplicationNotFoundError(f"application {application_id} not found")
            resume = self._resumes.get_by_application(application_id)
            if resume is not None:
                return _ResolvedBaseline(
                    resume=resume.content,
                    info=MatchBaseline(
                        kind=MatchBaselineKind.RESUME,
                        locale=resume.content.locale,
                        application_id=int(application_id),
                    ),
                )
        wanted = clean_locale(locale) if locale is not None else None
        return _ResolvedBaseline(
            resume=None,
            info=MatchBaseline(kind=MatchBaselineKind.PORTFOLIO, locale=wanted),
        )

    def _require_portfolio(self) -> Portfolio:
        portfolio = self._portfolio.get()
        if portfolio is None:
            raise PortfolioNotFoundError("portfolio must exist before matching")
        return portfolio

    @staticmethod
    def _best_portfolio_locale(
        job: Job,
        portfolio: Portfolio,
        algorithm: MatchAlgorithm,
    ) -> MatchResult:
        """Score every locale document; keep the max (first wins ties)."""
        best: MatchResult | None = None
        for locale in sorted(portfolio.documents):
            result = score_match(
                job,
                portfolio.documents[locale],
                algorithm,
                MatchBaseline(kind=MatchBaselineKind.PORTFOLIO, locale=locale),
            )
            if best is None or result.score > best.score:
                best = result
        if best is None:
            # Unreachable: PortfolioContent enforces at least one document.
            raise PortfolioNotFoundError("portfolio has no documents")
        return best


@dataclass(frozen=True, slots=True)
class RankJobsOptions:
    """Optional knobs for ``MatchService.rank_jobs`` (keeps arity <= 4)."""

    algorithm: MatchAlgorithm = DEFAULT_MATCH_ALGORITHM
    application_id: ApplicationId | None = None
    locale: str | None = None
    as_of: datetime | None = None


@dataclass(frozen=True, slots=True)
class _ResolvedBaseline:
    resume: ResumeContent | None
    info: MatchBaseline

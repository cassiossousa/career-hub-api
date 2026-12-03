#!/usr/bin/env python3
"""Match-score distribution report — dev tool, NOT a gate.

Scores the portfolio baseline against the newest ingested jobs per
source and prints per-source score histograms plus the most frequent
matched/missing terms. This is the before/after measurement for matching
engine changes (see ``docs/ats-match-research.md`` Part C); it is
deliberately not wired into ``verify_all`` — it needs a live database and
is non-deterministic by nature.

Usage::

    python scripts/match_eval.py [--per-source 50] [--algorithm hybrid]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy.orm import Session

from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.domain.jobs import JobFilter, JobRepository
from job_tracker_api.domain.matching import MatchAlgorithm, MatchResult
from job_tracker_api.infrastructure.config import get_settings
from job_tracker_api.infrastructure.database import build_session_factory
from job_tracker_api.infrastructure.logging import configure_logging
from job_tracker_api.infrastructure.repositories import SqlAlchemyJobRepository
from job_tracker_api.services.factory import build_match_service
from job_tracker_api.services.matching import MatchService

_BUCKETS = 10
_BAR_WIDTH = 40
_MAX_TERM_REPORT = 8


def _histogram(scores: list[int]) -> list[tuple[int, int]]:
    counts = [0] * _BUCKETS
    for score in scores:
        counts[min(score // 10, _BUCKETS - 1)] += 1
    return list(enumerate(counts))


def _bar(count: int, peak: int) -> str:
    if peak == 0 or count == 0:
        return ""
    return "#" * max(1, round(count / peak * _BAR_WIDTH))


@dataclass(frozen=True, slots=True)
class _ScoreOptions:
    per_source: int
    algorithm: MatchAlgorithm


def _score_source(
    match: MatchService,
    repo: JobRepository,
    source: JobSource,
    opts: _ScoreOptions,
) -> list[MatchResult]:
    page, _total = repo.list_filtered(
        filters=JobFilter(source=source),
        limit=opts.per_source,
        offset=0,
    )
    results: list[MatchResult] = []
    for job in page:
        try:
            results.append(match.match_job(job.id, algorithm=opts.algorithm))
        except Exception as exc:  # scoring must not sink the report
            print(f"  ! job {job.id}: {exc}", file=sys.stderr)
    return results


def _print_histogram(scores: list[int]) -> None:
    buckets = _histogram(scores)
    peak = max(count for _bucket, count in buckets)
    for bucket, count in buckets:
        if count:
            print(f"  {bucket * 10:>3}-{bucket * 10 + 9:<3} {count:>4} {_bar(count, peak)}")


def _print_terms(label: str, terms: Counter[str]) -> None:
    if terms:
        print(f"  {label}:", ", ".join(t for t, _ in terms.most_common(_MAX_TERM_REPORT)))


def _print_report(source: JobSource, results: list[MatchResult]) -> None:
    scores = [r.score for r in results]
    mean = sum(scores) / len(scores) if scores else 0.0
    print(f"\n{source.value}: n={len(scores)} mean={mean:.1f}")
    _print_histogram(scores)
    missing: Counter[str] = Counter()
    matched: Counter[str] = Counter()
    for result in results:
        missing.update(result.missing_terms)
        matched.update(result.matched_terms)
    _print_terms("top missing", missing)
    _print_terms("top matched", matched)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--per-source", type=int, default=50)
    parser.add_argument(
        "--algorithm",
        choices=[a.value for a in MatchAlgorithm],
        default=MatchAlgorithm.HYBRID.value,
    )
    args = parser.parse_args()
    configure_logging()

    settings = get_settings()
    _engine, factory = build_session_factory(settings)
    algorithm = MatchAlgorithm(args.algorithm)

    with factory() as session:
        _run_report(session, per_source=args.per_source, algorithm=algorithm)
    return 0


def _run_report(session: Session, *, per_source: int, algorithm: MatchAlgorithm) -> None:
    match = build_match_service(session)
    repo = SqlAlchemyJobRepository(session)
    opts = _ScoreOptions(per_source=per_source, algorithm=algorithm)
    for source in JobSource:
        if source in (JobSource.MANUAL, JobSource.OTHER):
            continue
        results = _score_source(match, repo, source, opts)
        if results:
            _print_report(source, results)


if __name__ == "__main__":
    raise SystemExit(main())

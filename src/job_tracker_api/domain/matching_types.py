"""Match scoring result types — provenance and breakdown dataclasses.

See ``.agents/context/0015-runtime-match-scoring.md``: scores are computed at
request time and never persisted.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from job_tracker_api.domain.validation import JobId


class MatchAlgorithm(StrEnum):
    """Selectable scoring algorithm (Taleo-style modes)."""

    KEYWORD = "keyword"
    TFIDF = "tfidf"
    HYBRID = "hybrid"


DEFAULT_MATCH_ALGORITHM = MatchAlgorithm.HYBRID

# Upper bound on job ids accepted by one bulk-ranking request.
MAX_RANK_JOB_IDS = 200


class MatchBaselineKind(StrEnum):
    """Which candidate document produced the score."""

    RESUME = "resume"
    PORTFOLIO = "portfolio"


@dataclass(frozen=True, slots=True)
class MatchBaseline:
    """Provenance of the candidate document used for scoring."""

    kind: MatchBaselineKind
    locale: str | None = None
    application_id: int | None = None


@dataclass(frozen=True, slots=True)
class RequirementMatch:
    """Per-requirement coverage detail."""

    text: str
    weight: int
    matched: bool
    score: int


@dataclass(frozen=True, slots=True)
class MatchResult:
    """Runtime match score plus its deterministic breakdown."""

    score: int
    algorithm: MatchAlgorithm
    components: Mapping[str, int]
    matched_terms: tuple[str, ...]
    missing_terms: tuple[str, ...]
    requirements: tuple[RequirementMatch, ...]
    baseline: MatchBaseline


@dataclass(frozen=True, slots=True)
class RankedMatchResult:
    """One job's runtime score inside a bulk ranking response."""

    job_id: JobId
    result: MatchResult

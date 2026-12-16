"""Deterministic runtime match scoring between jobs and candidate documents.

Scores are computed at request time and never persisted — see
``.agents/context/0015-runtime-match-scoring.md``. Three selectable algorithms mirror
ATS prior art: ``keyword`` (exact/stemmed coverage — Sólides, Ashby, Taleo
Exact), ``tfidf`` (term-frequency cosine — iCIMS, academic baselines), and
``hybrid`` (weighted ensemble — Gupy/SmartRecruiters-style adherence).

Determinism contract: no wall-clock, no randomness, no I/O; every emitted
collection is sorted; identical inputs always produce identical scores.

Implementation is split across ``matching_types`` (result dataclasses),
``matching_text`` (normalization/tokenization), and ``matching_engine``
(extraction + scoring); this module is the public import surface.
"""

from __future__ import annotations

from job_tracker_api.domain.matching_engine import score_match
from job_tracker_api.domain.matching_types import (
    DEFAULT_MATCH_ALGORITHM,
    MAX_RANK_JOB_IDS,
    MatchAlgorithm,
    MatchBaseline,
    MatchBaselineKind,
    MatchResult,
    RankedMatchResult,
    RequirementMatch,
)

__all__ = [
    "DEFAULT_MATCH_ALGORITHM",
    "MAX_RANK_JOB_IDS",
    "MatchAlgorithm",
    "MatchBaseline",
    "MatchBaselineKind",
    "MatchResult",
    "RankedMatchResult",
    "RequirementMatch",
    "score_match",
]

"""Deterministic match-scoring engine.

Extracts comparable text from job postings and candidate documents
(portfolio content or tailored resumes), computes the three algorithm
components (keyword coverage, TF-IDF cosine, skill coverage), and blends
them per ``MatchAlgorithm``. Pure functions only — see
``.agents/context/0015-runtime-match-scoring.md``. Text extraction lives in
``matching_extract``; tokenization in ``matching_text``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping

from job_tracker_api.domain.job_documents import JobDraft
from job_tracker_api.domain.job_types import MATCH_SCORE_MAX, MATCH_SCORE_MIN
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.matching_bm25 import bm25_fraction
from job_tracker_api.domain.matching_extract import (
    _candidate_all_text,
    _candidate_evidence,
    _candidate_sections,
    _candidate_skill_texts,
    _job_phrase_ngrams,
    _job_requirement_sets,
    _job_sections,
    _job_term_fields,
    _join,
    _text_ngrams,
)
from job_tracker_api.domain.matching_families import family_members
from job_tracker_api.domain.matching_text import _content_tokens
from job_tracker_api.domain.matching_tfidf import cosine, tfidf_vectors
from job_tracker_api.domain.matching_types import (
    MatchAlgorithm,
    MatchBaseline,
    MatchResult,
    RequirementMatch,
)
from job_tracker_api.domain.portfolio import PortfolioContent
from job_tracker_api.domain.resumes import ResumeContent

# --- Scoring primitives ------------------------------------------------------

_REQUIREMENT_MATCH_THRESHOLD = 0.5
_KEYWORD_REQ_WEIGHT = 0.6
_KEYWORD_TERM_WEIGHT = 0.4
# Rebalanced for the five-component ensemble: keyword coverage still
# leads (requirements + field-weighted terms); BM25 carries the dense
# semantic signal TF-IDF cosine could not (saturation + length norm,
# research C3); phrase evidence stays strong for multi-word skills.
_HYBRID_WEIGHTS: Mapping[str, float] = {
    "keyword": 0.45,
    "bm25": 0.20,
    "skill_coverage": 0.15,
    "phrases": 0.20,
}
_MAX_REPORTED_TERMS = 100


def _fraction(hits: int, total: int) -> float:
    return hits / total if total else 0.0


def _weighted_term_coverage(
    fields: tuple[tuple[frozenset[str], float], ...],
    evidence: Mapping[str, float],
) -> float:
    """Field-weighted term coverage: title tokens count 3x body tokens,
    and each candidate token contributes its evidence weight (structured
    skill declarations 1.0, prose-only mentions 0.5)."""
    numerator = 0.0
    denominator = 0.0
    for terms, weight in fields:
        if not terms:
            continue
        numerator += weight * sum(evidence.get(term, 0.0) for term in terms)
        denominator += weight * len(terms)
    return numerator / denominator if denominator else 0.0


def _req_token_evidence(term: str, evidence: Mapping[str, float]) -> float:
    """Best candidate evidence for a requirement token.

    Family members count as equivalent (``nosql`` is covered by MongoDB or
    DynamoDB evidence; ``sql`` by PostgreSQL) — families are disjoint, so
    non-relational evidence never satisfies a relational requirement.
    """
    best = evidence.get(term, 0.0)
    for member in family_members(term):
        best = max(best, evidence.get(member, 0.0))
    return best


def _keyword_components(
    job: Job | JobDraft,
    evidence: Mapping[str, float],
) -> tuple[float, tuple[RequirementMatch, ...]]:
    """Weighted requirement coverage blended with field-weighted terms."""
    req_matches: list[RequirementMatch] = []
    weighted = 0.0
    weight_total = 0
    for req, req_tokens in zip(job.requirements, _job_requirement_sets(job), strict=True):
        frac = (
            1.0
            if not req_tokens
            else sum(_req_token_evidence(term, evidence) for term in req_tokens) / len(req_tokens)
        )
        matched = frac >= _REQUIREMENT_MATCH_THRESHOLD
        req_matches.append(
            RequirementMatch(
                text=req.text,
                weight=req.weight,
                matched=matched,
                score=round(MATCH_SCORE_MIN + frac * (MATCH_SCORE_MAX - MATCH_SCORE_MIN)),
            )
        )
        weighted += req.weight * frac
        weight_total += req.weight
    req_cov = weighted / weight_total if weight_total else 0.0
    kw_cov = _weighted_term_coverage(_job_term_fields(job), evidence)
    if job.requirements:
        score = _KEYWORD_REQ_WEIGHT * req_cov + _KEYWORD_TERM_WEIGHT * kw_cov
    else:
        score = kw_cov
    return score, tuple(req_matches)


def _skill_coverage(
    job: Job | JobDraft,
    candidate_skill_tokens: frozenset[str],
) -> float:
    """Skill-term coverage against the requirement/title basis only.

    Never falls back to all job terms (research C5): boilerplate and body
    prose would dilute the basis toward zero on long postings. Title is
    the fallback basis for jobs with no extracted requirements.
    """
    req_terms = frozenset().union(*_job_requirement_sets(job)) if job.requirements else frozenset()
    basis = req_terms or _content_tokens(job.title)
    if not basis:
        return 0.0
    return _fraction(len(basis & candidate_skill_tokens), len(basis))


def _phrase_coverage(
    job: Job | JobDraft,
    candidate_texts: list[str],
) -> float:
    """N-gram coverage of job title/short-requirement phrases."""
    job_ngrams = _job_phrase_ngrams(job)
    if not job_ngrams:
        return 0.0
    candidate_ngrams = _text_ngrams(candidate_texts)
    return _fraction(len(job_ngrams & candidate_ngrams), len(job_ngrams))


def _reported_terms(
    job: Job | JobDraft, candidate_tokens: frozenset[str]
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Job terms ranked by frequency then alphabetically; capped deterministically."""
    tf: Counter[str] = Counter()
    for section in _job_sections(job):
        tf.update(_content_tokens(section))
    ranked = sorted(tf, key=lambda term: (-tf[term], term))[:_MAX_REPORTED_TERMS]
    matched = tuple(term for term in ranked if term in candidate_tokens)
    missing = tuple(term for term in ranked if term not in candidate_tokens)
    return matched, missing


def _to_score(fraction: float) -> int:
    return round(MATCH_SCORE_MIN + fraction * (MATCH_SCORE_MAX - MATCH_SCORE_MIN))


def score_match(
    job: Job | JobDraft,
    candidate: PortfolioContent | ResumeContent,
    algorithm: MatchAlgorithm,
    baseline: MatchBaseline,
) -> MatchResult:
    """Score ``job`` against ``candidate`` with the selected algorithm.

    Pure function: same inputs always yield the same ``MatchResult``.
    """
    candidate_texts = _candidate_sections(candidate)
    candidate_tokens = _content_tokens(_candidate_all_text(candidate))
    job_texts = _job_sections(job)

    keyword_frac, requirements = _keyword_components(job, _candidate_evidence(candidate))
    candidate_skill_texts = _candidate_skill_texts(candidate)
    job_tf, cand_tf, idf = tfidf_vectors(job_texts, [*candidate_texts, *candidate_skill_texts])
    tfidf_frac = cosine(job_tf, cand_tf, idf)
    skill_frac = _skill_coverage(job, _content_tokens(_join(candidate_skill_texts)))
    phrase_frac = _phrase_coverage(job, [*candidate_texts, *candidate_skill_texts])
    # BM25 query = dense signal fields only (title + requirements):
    # body prose would inflate the query-term ceiling toward zero,
    # the same dilution _skill_coverage avoids (research C5).
    bm25_query = [job.title, *(req.text for req in job.requirements)]
    bm25_frac = bm25_fraction(bm25_query, [*candidate_texts, *candidate_skill_texts])

    components = {
        "keyword": _to_score(keyword_frac),
        "tfidf": _to_score(tfidf_frac),
        "bm25": _to_score(bm25_frac),
        "skill_coverage": _to_score(skill_frac),
        "phrases": _to_score(phrase_frac),
    }

    if algorithm is MatchAlgorithm.KEYWORD:
        score = components["keyword"]
    elif algorithm is MatchAlgorithm.TFIDF:
        score = components["tfidf"]
    else:
        score = round(sum(_HYBRID_WEIGHTS[name] * components[name] for name in _HYBRID_WEIGHTS))
    score = max(MATCH_SCORE_MIN, min(MATCH_SCORE_MAX, score))

    matched_terms, missing_terms = _reported_terms(job, candidate_tokens)
    return MatchResult(
        score=score,
        algorithm=algorithm,
        components=components,
        matched_terms=matched_terms,
        missing_terms=missing_terms,
        requirements=requirements,
        baseline=baseline,
    )

"""Deterministic match-scoring engine.

Extracts comparable text from job postings and candidate documents
(portfolio content or tailored resumes), computes the three algorithm
components (keyword coverage, TF-IDF cosine, skill coverage), and blends
them per ``MatchAlgorithm``. Pure functions only — see
``.agents/context/0015-runtime-match-scoring.md``.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping

from job_tracker_api.domain.job_documents import JobDraft
from job_tracker_api.domain.job_types import MATCH_SCORE_MAX, MATCH_SCORE_MIN
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.matching_text import _content_tokens
from job_tracker_api.domain.matching_types import (
    MatchAlgorithm,
    MatchBaseline,
    MatchResult,
    RequirementMatch,
)
from job_tracker_api.domain.portfolio import PortfolioContent
from job_tracker_api.domain.resumes import ResumeContent

# --- Candidate (resume / portfolio document) extraction ----------------------


def _join(parts: Iterable[str | None]) -> str:
    return " ".join(part for part in parts if part)


def _candidate_sections(doc: PortfolioContent | ResumeContent) -> list[str]:
    """One text blob per logical section — the deterministic IDF corpus."""
    basics = doc.basics
    sections = [
        _join([basics.headline, basics.subtitle, basics.location]),
    ]
    for entry in doc.experience:
        bullets = " ".join(bullet.text for bullet in entry.bullets)
        sections.append(_join([entry.role, entry.company, entry.location or "", bullets]))
    for group in doc.skill_groups:
        sections.append(_join([group.category.value, *group.items]))
    for project in doc.projects:
        sections.append(
            _join(
                [
                    project.title,
                    project.summary,
                    project.category or "",
                    " ".join(project.highlights),
                ]
            )
        )
    if isinstance(doc, ResumeContent):
        sections.append(doc.summary)
        for edu in doc.education:
            sections.append(
                _join(
                    [
                        edu.institution,
                        edu.degree,
                        edu.field_of_study or "",
                        edu.details or "",
                    ]
                )
            )
        for cert in doc.certifications:
            sections.append(_join([cert.name, cert.issuer or ""]))
        for lang in doc.languages:
            sections.append(_join([lang.name, lang.proficiency or ""]))
    return [section for section in sections if section]


def _candidate_skill_texts(doc: PortfolioContent | ResumeContent) -> list[str]:
    """Structured skill declarations only (groups, bullet skills, tech/topics)."""
    texts: list[str] = []
    for group in doc.skill_groups:
        texts.extend(group.items)
    for entry in doc.experience:
        for bullet in entry.bullets:
            texts.extend(bullet.skills)
    for project in doc.projects:
        texts.extend(project.technologies)
        texts.extend(project.topics)
    return texts


def _candidate_all_text(doc: PortfolioContent | ResumeContent) -> str:
    return _join([*_candidate_sections(doc), *_candidate_skill_texts(doc)])


# --- Job extraction ----------------------------------------------------------


def _job_sections(job: Job | JobDraft) -> list[str]:
    sections = [job.title]
    if job.description:
        sections.append(job.description)
    sections.extend(req.text for req in job.requirements)
    return sections


def _job_requirement_sets(job: Job | JobDraft) -> tuple[frozenset[str], ...]:
    return tuple(_content_tokens(req.text) for req in job.requirements)


def _job_terms(job: Job | JobDraft) -> frozenset[str]:
    return _content_tokens(_join(_job_sections(job)))


# --- Scoring primitives ------------------------------------------------------

_REQUIREMENT_MATCH_THRESHOLD = 0.5
_KEYWORD_REQ_WEIGHT = 0.6
_KEYWORD_TERM_WEIGHT = 0.4
_HYBRID_WEIGHTS: Mapping[str, float] = {
    "keyword": 0.5,
    "tfidf": 0.3,
    "skill_coverage": 0.2,
}
_MAX_REPORTED_TERMS = 100


def _fraction(hits: int, total: int) -> float:
    return hits / total if total else 0.0


def _keyword_components(
    job: Job | JobDraft,
    candidate_tokens: frozenset[str],
    job_terms: frozenset[str],
) -> tuple[float, tuple[RequirementMatch, ...]]:
    """Weighted requirement coverage blended with raw keyword coverage."""
    req_matches: list[RequirementMatch] = []
    weighted = 0.0
    weight_total = 0
    for req, req_tokens in zip(job.requirements, _job_requirement_sets(job), strict=True):
        frac = (
            1.0
            if not req_tokens
            else _fraction(len(req_tokens & candidate_tokens), len(req_tokens))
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
    kw_cov = _fraction(len(job_terms & candidate_tokens), len(job_terms))
    if job.requirements:
        score = _KEYWORD_REQ_WEIGHT * req_cov + _KEYWORD_TERM_WEIGHT * kw_cov
    else:
        score = kw_cov
    return score, tuple(req_matches)


def _tfidf_vectors(
    job_texts: list[str], candidate_texts: list[str]
) -> tuple[Counter[str], Counter[str], dict[str, float]]:
    """TF-IDF vectors; IDF corpus = job + candidate section documents."""
    job_docs = [_content_tokens(text) for text in job_texts]
    cand_docs = [_content_tokens(text) for text in candidate_texts]
    all_docs = [doc for doc in (*job_docs, *cand_docs) if doc]
    df: Counter[str] = Counter()
    for doc in all_docs:
        df.update(doc)
    idf = {term: math.log(1 + len(all_docs) / count) for term, count in df.items()}
    job_tf: Counter[str] = Counter()
    cand_tf: Counter[str] = Counter()
    for doc in job_docs:
        job_tf.update(doc)
    for doc in cand_docs:
        cand_tf.update(doc)
    return job_tf, cand_tf, idf


def _cosine(job_tf: Counter[str], cand_tf: Counter[str], idf: Mapping[str, float]) -> float:
    vocab = set(job_tf) | set(cand_tf)
    if not vocab:
        return 0.0
    dot = 0.0
    job_norm = 0.0
    cand_norm = 0.0
    for term in vocab:
        weight = idf.get(term, 0.0)
        j = job_tf.get(term, 0) * weight
        c = cand_tf.get(term, 0) * weight
        dot += j * c
        job_norm += j * j
        cand_norm += c * c
    if job_norm == 0.0 or cand_norm == 0.0:
        return 0.0
    return dot / math.sqrt(job_norm * cand_norm)


def _skill_coverage(
    job: Job | JobDraft,
    job_terms: frozenset[str],
    candidate_skill_tokens: frozenset[str],
) -> float:
    req_terms = frozenset().union(*_job_requirement_sets(job)) if job.requirements else frozenset()
    basis = req_terms or job_terms
    if not basis:
        return 0.0
    return _fraction(len(basis & candidate_skill_tokens), len(basis))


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
    job_terms = _job_terms(job)
    job_texts = _job_sections(job)

    keyword_frac, requirements = _keyword_components(job, candidate_tokens, job_terms)
    candidate_skill_texts = _candidate_skill_texts(candidate)
    job_tf, cand_tf, idf = _tfidf_vectors(job_texts, [*candidate_texts, *candidate_skill_texts])
    tfidf_frac = _cosine(job_tf, cand_tf, idf)
    skill_frac = _skill_coverage(job, job_terms, _content_tokens(_join(candidate_skill_texts)))

    components = {
        "keyword": _to_score(keyword_frac),
        "tfidf": _to_score(tfidf_frac),
        "skill_coverage": _to_score(skill_frac),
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

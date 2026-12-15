"""BM25-lite relevance scoring for match (domain layer).

Replaces the degenerate per-pair cosine with Robertson BM25 term
saturation and document-length normalization (research C3,
``docs/ats-match-research.md``): repeated terms cannot linearly
inflate a score, and dense short sections beat padded long ones. The
IDF corpus stays the job+candidate section pair — small by design —
but saturation and length norm are what actually discriminate here.

``bm25_fraction`` returns a deterministic fraction in ``[0, 1]``:
the ceiling is each query term matched once (tf=1) in an
average-length document — the intuitive "perfect coverage" point —
so the fraction reads as idf-weighted query coverage with BM25
saturation and length norm shaping the partial credit. Candidate
documents are scored independently and the best section wins — a
recruiter scans for the strongest evidence, not the average.

Pure functions only; see ``.agents/context/0015-runtime-match-scoring.md``.
"""

from __future__ import annotations

import math
from collections import Counter

from job_tracker_api.domain.matching_text import _content_token_seq

# Robertson & Zaragoza (2009) defaults: k1 controls term-frequency
# saturation, b controls document-length normalization.
_BM25_K1 = 1.2
_BM25_B = 0.75


def _doc_counter(text: str) -> Counter[str]:
    return Counter(_content_token_seq(text))


def _idf(df: Counter[str], total_docs: int) -> dict[str, float]:
    """BM25 inverse document frequency over the per-pair corpus."""
    return {
        term: math.log(1 + (total_docs - freq + 0.5) / (freq + 0.5)) for term, freq in df.items()
    }


def _doc_score(
    query_terms: frozenset[str],
    doc: Counter[str],
    idf: dict[str, float],
    avg_len: float,
) -> float:
    """BM25 score of one candidate document against the query terms."""
    if not doc:
        return 0.0
    doc_len = sum(doc.values())
    length_norm = _BM25_K1 * (1 - _BM25_B + _BM25_B * doc_len / avg_len)
    score = 0.0
    for term in query_terms:
        tf = doc.get(term, 0)
        if not tf:
            continue
        saturated = tf * (_BM25_K1 + 1) / (tf + length_norm)
        score += idf.get(term, 0.0) * saturated
    return score


def _nonempty_counters(texts: list[str]) -> list[Counter[str]]:
    return [doc for doc in (_doc_counter(t) for t in texts if t) if doc]


def _idf_table(corpus: list[Counter[str]]) -> dict[str, float]:
    df: Counter[str] = Counter()
    for doc in corpus:
        df.update(doc.keys())
    return _idf(df, len(corpus))


def _idf_corpus(
    job_texts: list[str], candidate_texts: list[str]
) -> tuple[frozenset[str], list[Counter[str]], dict[str, float], float] | None:
    """Build query terms, candidate docs, IDF table, and avg length.

    Returns ``None`` when either side has no usable content.
    """
    job_docs = _nonempty_counters(job_texts)
    cand_docs = _nonempty_counters(candidate_texts)
    query_terms = frozenset().union(*job_docs)
    if not cand_docs or not query_terms:
        return None
    corpus = [doc for doc in (*job_docs, *cand_docs) if doc]
    # cand_docs holds only non-empty counters, so avg_len is always > 0.
    avg_len = sum(sum(doc.values()) for doc in cand_docs) / len(cand_docs)
    return query_terms, cand_docs, _idf_table(corpus), avg_len


def bm25_fraction(job_texts: list[str], candidate_texts: list[str]) -> float:
    """Best-section BM25 relevance of the job against the candidate.

    Job texts form one query (binary term presence, idf-weighted);
    each candidate text is an independent document. Returns the best
    document's score normalized by the theoretical per-term ceiling.
    """
    prepared = _idf_corpus(job_texts, candidate_texts)
    if prepared is None:
        return 0.0
    query_terms, cand_docs, idf, avg_len = prepared

    # Ceiling: every query term at tf=1 in an average-length doc yields
    # f = (k1+1)/(1+k1) = 1.0 per term, so the ideal score is sum(idf).
    # Every query term appears in the corpus with df >= 1, so idf > 0 and
    # the ceiling is strictly positive whenever query_terms is non-empty.
    ceiling = sum(idf.get(term, 0.0) for term in query_terms)
    best = max(_doc_score(query_terms, doc, idf, avg_len) for doc in cand_docs)
    return min(1.0, best / ceiling)

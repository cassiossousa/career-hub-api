"""TF-IDF vectors and cosine similarity for match scoring.

Split from ``matching_engine.py`` to keep the scoring orchestration under
the module length cap. The IDF corpus is the job + candidate section
documents of the pair being scored — degenerate per-pair corpus, which
is why TF-IDF carries the lowest hybrid weight.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping

from job_tracker_api.domain.matching_text import _content_tokens


def tfidf_vectors(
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


def cosine(job_tf: Counter[str], cand_tf: Counter[str], idf: Mapping[str, float]) -> float:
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

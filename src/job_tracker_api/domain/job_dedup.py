"""Fuzzy duplicate-opening detection across ingestion sources.

Different boards often list the same role at the same company. Exact dedup
already happens on ``url`` / ``(source, external_id)`` at upsert time; this
module adds a read-only, deterministic scan that groups *likely* duplicates
across sources so a human can review them — it never merges or closes rows.

Matching semantics mirror jobfit's ``memory.SeenStore``: company names
compare after stripping legal suffixes; role titles compare as word
multisets (order-free) with synonym folding, gender-marker removal, and
typo tolerance — but a genuinely different word still means a different
job. See ``.agents/context/0036-board-fetchers-ranking-dedup.md``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher

from job_tracker_api.domain.jobs import Job

# Minimum difflib ratio for two title words to count as one word with a typo.
_WORD_TYPO_RATIO = 0.80
# Words shorter than this must match exactly; short words are too easy to confuse.
_TYPO_MIN_LENGTH = 4
MAX_DUPLICATE_GROUPS = 100

_NON_ALNUM = re.compile(r"[^\w\s]", re.UNICODE)
_WS = re.compile(r"\s+")

# Gender markers that European postings append, e.g. "(m/f/d)" or "(m/w/x)".
_GENDER_MARKERS = frozenset({"m", "f", "d", "w", "x"})

# Words that name the same thing in job titles, mapped to one spelling.
_ROLE_SYNONYMS = {
    "developer": "engineer",
    "dev": "engineer",
    "sr": "senior",
    "jr": "junior",
}

# Legal-form suffixes stripped before comparing company names.
_COMPANY_SUFFIXES = frozenset(
    {
        "gmbh",
        "ag",
        "ltd",
        "inc",
        "incorporated",
        "corp",
        "corporation",
        "llc",
        "plc",
        "bv",
        "oy",
        "ab",
        "as",
        "kk",
        "pty",
        "sa",
        "srl",
        "aps",
        "limited",
    }
)


def _tokens(text: str) -> list[str]:
    return _WS.sub(" ", _NON_ALNUM.sub(" ", text.casefold())).split()


def normalize_company(company: str) -> str:
    """Casefolded name with punctuation and legal suffixes removed."""
    words = [token for token in _tokens(company) if token not in _COMPANY_SUFFIXES]
    return " ".join(words)


def _role_words(title: str) -> list[str]:
    """Sorted title words with synonyms unified and gender markers dropped."""
    words = (_ROLE_SYNONYMS.get(word, word) for word in _tokens(title))
    return sorted(word for word in words if word not in _GENDER_MARKERS)


def _same_word(left: str, right: str) -> bool:
    if left == right:
        return True
    return (
        min(len(left), len(right)) >= _TYPO_MIN_LENGTH
        and SequenceMatcher(None, left, right).ratio() >= _WORD_TYPO_RATIO
    )


def same_role(left_title: str, right_title: str) -> bool:
    """True when both titles have the same words, in any order, allowing typos.

    Every word must pair with one word of the other title: equal, or a typo
    of it (long words only). An added, removed, or swapped word means a
    different job — "Senior Data Engineer" is not "Backend Engineer".
    """
    left, right = _role_words(left_title), _role_words(right_title)
    if len(left) != len(right):
        return False
    unmatched = list(right)
    for word in left:
        if word in unmatched:
            unmatched.remove(word)
            continue
        typo = next((other for other in unmatched if _same_word(word, other)), None)
        if typo is None:
            return False
        unmatched.remove(typo)
    return True


def location_bucket(job: Job) -> str:
    """Coarse location key: remote postings collapse to ``remote``."""
    if job.remote or "remote" in job.location.casefold():
        return "remote"
    return " ".join(_tokens(job.location))


def _locations_compatible(a: Job, b: Job) -> bool:
    bucket_a = location_bucket(a)
    bucket_b = location_bucket(b)
    if bucket_a == bucket_b:
        return True
    # Remote postings match any concrete location; two different concrete
    # locations are different openings.
    return bucket_a == "remote" or bucket_b == "remote" or not bucket_a or not bucket_b


@dataclass(frozen=True, slots=True)
class DuplicateGroup:
    """A cluster of likely-duplicate postings (read-only advisory)."""

    canonical_key: str
    job_ids: tuple[int, ...]


def canonical_opening_key(job: Job) -> str:
    """Deterministic cross-source identity guess for one posting."""
    return "|".join(
        (normalize_company(job.company), " ".join(_role_words(job.title)), location_bucket(job))
    )


def _maybe_union_opening(job_a: Job, job_b: Job, union: Callable[[int, int], None]) -> None:
    if same_role(job_a.title, job_b.title) and _locations_compatible(job_a, job_b):
        union(int(job_a.id), int(job_b.id))


def _merge_company_duplicates(
    company_jobs: list[Job],
    union: Callable[[int, int], None],
) -> None:
    """Union postings within one company bucket that look like the same opening."""
    for i, job_a in enumerate(company_jobs):
        for job_b in company_jobs[i + 1 :]:
            _maybe_union_opening(job_a, job_b, union)


def find_duplicate_groups(jobs: Iterable[Job]) -> tuple[DuplicateGroup, ...]:
    """Cluster jobs that look like the same opening posted on several boards.

    Buckets by normalized company first, then union-find merges postings
    whose role titles match (``same_role``) and whose locations do not
    contradict. Deterministic: input order never affects the output.
    """
    ordered = sorted(jobs, key=lambda job: int(job.id))
    by_company: dict[str, list[Job]] = {}
    for job in ordered:
        company = normalize_company(job.company)
        if company:
            by_company.setdefault(company, []).append(job)

    parent: dict[int, int] = {int(job.id): int(job.id) for job in ordered}

    def find(node: int) -> int:
        root = node
        while parent[root] != root:
            root = parent[root]
        while parent[node] != node:
            parent[node], node = root, parent[node]
        return root

    def union(a: int, b: int) -> None:
        root_a, root_b = find(a), find(b)
        if root_a != root_b:
            parent[max(root_a, root_b)] = min(root_a, root_b)

    for company_jobs in by_company.values():
        _merge_company_duplicates(company_jobs, union)

    clusters: dict[int, list[int]] = {}
    by_id = {int(job.id): job for job in ordered}
    for job in ordered:
        clusters.setdefault(find(int(job.id)), []).append(int(job.id))

    groups = [
        DuplicateGroup(
            canonical_key=canonical_opening_key(by_id[ids[0]]),
            job_ids=tuple(sorted(ids)),
        )
        for ids in clusters.values()
        if len(ids) > 1
    ]
    groups.sort(key=lambda group: (-len(group.job_ids), group.job_ids[0]))
    return tuple(groups[:MAX_DUPLICATE_GROUPS])

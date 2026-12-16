"""Text extraction for match scoring: job and candidate document sections.

Pure helpers that turn a ``Job``/``JobDraft`` or a ``PortfolioContent``/
``ResumeContent`` into comparable text blobs and token sets. Consumed by
``matching_engine``; see ``.agents/context/0015-runtime-match-scoring.md``.
"""

from __future__ import annotations

from collections.abc import Iterable

from job_tracker_api.domain.job_documents import JobDraft
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.matching_text import (
    _content_token_seq,
    _content_tokens,
)
from job_tracker_api.domain.portfolio import PortfolioContent
from job_tracker_api.domain.portfolio_experience import ExperienceEntry
from job_tracker_api.domain.requirement_extract import _heading_key, _looks_like_heading
from job_tracker_api.domain.requirement_lexicon import _LEGAL_HEADINGS
from job_tracker_api.domain.resumes import ResumeContent


def _join(parts: Iterable[str | None]) -> str:
    return " ".join(part for part in parts if part)


# Headings whose sections are job-board boilerplate (benefits, company
# pitch, legal, application instructions) — real ATS ignore these when
# extracting skills (Workday Skill Extract precedent; research C2).
_BOILERPLATE_HEADINGS = _LEGAL_HEADINGS | frozenset(
    {
        "beneficios",
        "benefícios",
        "benefits",
        "benefits and perks",
        "benefits & perks",
        "perks",
        "vantagens",
        "sobre a empresa",
        "about us",
        "about the company",
        "quem somos",
        "a empresa",
        "the company",
        "nossa empresa",
        "como se candidatar",
        "como aplicar",
        "how to apply",
        "candidatura",
        "nossos diferenciais",
        "diferenciais da empresa",
    }
)


def _body_line_keep(line: str, skipping: bool) -> tuple[bool, str | None]:
    """Next ``skipping`` state plus the line to keep (None = drop it)."""
    if not line:
        return skipping, None
    key = _heading_key(line)
    if key in _BOILERPLATE_HEADINGS:
        return True, None
    if _looks_like_heading(line, key):
        return False, None
    if skipping:
        return True, None
    return False, line


def _job_body_text(description: str) -> str:
    """Description with boilerplate sections and heading lines removed.

    A boilerplate section runs from its heading until the next
    heading-shaped line; non-boilerplate headings are dropped as noise but
    their sections are kept.
    """
    keep: list[str] = []
    skipping = False
    for raw_line in description.splitlines():
        line = raw_line.strip()
        skipping, kept = _body_line_keep(line, skipping)
        if kept is not None:
            keep.append(kept)
    return "\n".join(keep)


def _experience_sections(doc: PortfolioContent | ResumeContent) -> list[str]:
    return [
        _join([entry.role, entry.company, entry.location or "", _bullet_text(entry)])
        for entry in doc.experience
    ]


def _bullet_text(entry: ExperienceEntry) -> str:
    return " ".join(bullet.text for bullet in entry.bullets)


def _project_sections(doc: PortfolioContent | ResumeContent) -> list[str]:
    return [
        _join(
            [
                project.title,
                project.summary,
                " ".join(project.highlights),
                " ".join(project.topics),
            ]
        )
        for project in doc.projects
    ]


def _resume_tail_sections(doc: ResumeContent) -> list[str]:
    sections = [
        _join([edu.institution, edu.degree, edu.field_of_study or "", edu.details or ""])
        for edu in doc.education
    ]
    sections.extend(_join([cert.name, cert.issuer or ""]) for cert in doc.certifications)
    sections.extend(_join([lang.name, lang.proficiency or ""]) for lang in doc.languages)
    return sections


def _portfolio_language_sections(doc: PortfolioContent) -> list[str]:
    return [_join([lang.language.value, lang.proficiency]) for lang in doc.languages]


def _candidate_sections(doc: PortfolioContent | ResumeContent) -> list[str]:
    """One text blob per logical section — the deterministic IDF corpus."""
    basics = doc.basics
    sections = [
        _join([basics.headline, basics.subtitle, basics.location]),
        *_experience_sections(doc),
        *(_join([group.category, *group.items]) for group in doc.skill_groups),
        *_project_sections(doc),
        doc.summary,
    ]
    if isinstance(doc, ResumeContent):
        sections.extend(_resume_tail_sections(doc))
    else:
        sections.extend(_portfolio_language_sections(doc))
    return [section for section in sections if section]


def _candidate_skill_texts(doc: PortfolioContent | ResumeContent) -> list[str]:
    """Structured skill declarations only (groups, bullet skills, tech, topics)."""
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


# Candidate-side evidence tiers: structured skill declarations
# (skill groups, bullet skills, technologies, topics) are explicit
# claims; prose mentions are weaker evidence and count half.
_STRUCTURED_EVIDENCE = 1.0
_PROSE_EVIDENCE = 0.5


def _candidate_skill_tokens(doc: PortfolioContent | ResumeContent) -> frozenset[str]:
    return _content_tokens(_join(_candidate_skill_texts(doc)))


def _candidate_evidence(doc: PortfolioContent | ResumeContent) -> dict[str, float]:
    """Per-token evidence weight: 1.0 structured, 0.5 prose-only."""
    skill_tokens = _candidate_skill_tokens(doc)
    prose_tokens = _content_tokens(_join(_candidate_sections(doc))) - skill_tokens
    evidence = dict.fromkeys(prose_tokens, _PROSE_EVIDENCE)
    evidence.update((token, _STRUCTURED_EVIDENCE) for token in skill_tokens)
    return evidence


def _job_sections(job: Job | JobDraft) -> list[str]:
    sections = [job.title]
    if job.description:
        sections.append(_job_body_text(job.description))
    sections.extend(req.text for req in job.requirements)
    return sections


def _job_requirement_sets(job: Job | JobDraft) -> tuple[frozenset[str], ...]:
    return tuple(_content_tokens(req.text) for req in job.requirements)


def _job_terms(job: Job | JobDraft) -> frozenset[str]:
    return _content_tokens(_join(_job_sections(job)))


def _job_term_fields(job: Job | JobDraft) -> tuple[tuple[frozenset[str], float], ...]:
    """(term set, field weight) pairs for field-weighted coverage.

    Title tokens weigh 3x body tokens (Jobscan/Greenhouse field-weighting
    precedent); requirements are scored separately by ``req_cov``.
    """
    fields: list[tuple[frozenset[str], float]] = [
        (_content_tokens(job.title), 3.0),
    ]
    if job.description:
        body_terms = _content_tokens(_job_body_text(job.description))
        if body_terms:
            fields.append((body_terms, 1.0))
    return tuple(fields)


_PHRASE_MAX_SEQ = 10


def _text_ngrams(texts: Iterable[str]) -> frozenset[tuple[str, ...]]:
    """Content-token n-grams (2-3) unioned across the given texts."""
    ngrams: set[tuple[str, ...]] = set()
    for text in texts:
        seq = _content_token_seq(text)
        for n in (2, 3):
            ngrams.update(tuple(seq[i : i + n]) for i in range(len(seq) - n + 1))
    return frozenset(ngrams)


def _job_phrase_ngrams(job: Job | JobDraft) -> frozenset[tuple[str, ...]]:
    """N-grams from title + short requirement texts — the dense signal
    fields; body prose contributes unigram coverage. Sentence-length
    requirements (``> _PHRASE_MAX_SEQ`` tokens) are unigram-scored only:
    their word order is prose, not a skill phrase."""
    texts = [job.title]
    for req in job.requirements:
        seq = _content_token_seq(req.text)
        if 2 <= len(seq) <= _PHRASE_MAX_SEQ:
            texts.append(req.text)
    return _text_ngrams(texts)

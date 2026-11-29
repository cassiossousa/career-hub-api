"""Text extraction for match scoring: job and candidate document sections.

Pure helpers that turn a ``Job``/``JobDraft`` or a ``PortfolioContent``/
``ResumeContent`` into comparable text blobs and token sets. Consumed by
``matching_engine``; see ``.agents/context/0015-runtime-match-scoring.md``.
"""

from __future__ import annotations

from collections.abc import Iterable

from job_tracker_api.domain.job_documents import JobDraft
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.matching_text import _content_tokens
from job_tracker_api.domain.portfolio import PortfolioContent
from job_tracker_api.domain.resumes import ResumeContent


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
        sections.append(_join([group.category, *group.items]))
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
    sections.append(doc.summary)
    if isinstance(doc, ResumeContent):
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

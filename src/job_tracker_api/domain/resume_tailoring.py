"""Deterministic resume-tailoring helpers: suggestions and fabrication guards.

``suggest_tailoring`` turns a runtime ``MatchResult`` plus the job posting
into concrete, honest guidance (which terms the matcher found missing, which
requirements are unmet). ``validate_tailored_resume`` is the anti-fabrication
guard for LLM-produced drafts: a tailored resume may reorder, reword, and
retag — it must never change who the candidate is (name, employers, dates,
education, certifications, languages, projects, contact links). See
``.agents/context/0035-resume-document-schema.md``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from job_tracker_api.domain.job_documents import JobDraft
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.matching_types import (
    MatchBaselineKind,
    MatchResult,
    RequirementMatch,
)
from job_tracker_api.domain.resumes import ResumeContent

MAX_SUGGESTION_TERMS = 25
MAX_SUGGESTION_REQUIREMENTS = 20
MAX_TAILORING_VIOLATIONS = 10

_WS = re.compile(r"\s+")
_NON_ALNUM = re.compile(r"[^\w\s]", re.UNICODE)


class TailoringGuidance(StrEnum):
    """Deterministic guidance codes attached to every suggestion set."""

    EMPHASIZE_MATCHED_TERMS = "emphasize_matched_terms"
    ADDRESS_MISSING_TERMS = "address_missing_terms"
    STRENGTHEN_SUMMARY = "strengthen_summary"
    TAG_BULLETS_WITH_SKILLS = "tag_bullets_with_skills"
    KEEP_FACTS_UNCHANGED = "keep_facts_unchanged"
    REVIEW_BEFORE_SUBMIT = "review_before_submit"


@dataclass(frozen=True, slots=True)
class TailoringSuggestions:
    """Honest, deterministic tailoring guidance for one job opening."""

    missing_terms: tuple[str, ...]
    unmet_requirements: tuple[RequirementMatch, ...]
    suggested_skill_terms: tuple[str, ...]
    guidance: tuple[TailoringGuidance, ...]


def _normalize(text: str) -> str:
    """Casefold, drop punctuation, collapse whitespace for comparisons."""
    return _WS.sub(" ", _NON_ALNUM.sub(" ", text.casefold())).strip()


def _job_requirement_corpus(job: Job | JobDraft) -> str:
    parts = [req.text for req in job.requirements]
    if job.description:
        parts.append(job.description)
    return _normalize(" ".join(parts))


def _unmet_requirements(match: MatchResult) -> tuple[RequirementMatch, ...]:
    return tuple(req for req in match.requirements if not req.matched)[:MAX_SUGGESTION_REQUIREMENTS]


def _skill_terms(missing: tuple[str, ...], corpus: str) -> tuple[str, ...]:
    return tuple(term for term in missing if _normalize(term) and _normalize(term) in corpus)[
        :MAX_SUGGESTION_TERMS
    ]


def _guidance_for(match: MatchResult) -> tuple[TailoringGuidance, ...]:
    guidance: list[TailoringGuidance] = []
    if match.matched_terms:
        guidance.append(TailoringGuidance.EMPHASIZE_MATCHED_TERMS)
    if match.missing_terms:
        guidance.append(TailoringGuidance.ADDRESS_MISSING_TERMS)
    if match.baseline.kind is MatchBaselineKind.RESUME:
        guidance.append(TailoringGuidance.STRENGTHEN_SUMMARY)
    return (
        *guidance,
        TailoringGuidance.TAG_BULLETS_WITH_SKILLS,
        TailoringGuidance.KEEP_FACTS_UNCHANGED,
        TailoringGuidance.REVIEW_BEFORE_SUBMIT,
    )


def suggest_tailoring(
    job: Job | JobDraft,
    match: MatchResult,
) -> TailoringSuggestions:
    """Derive suggestions from the match breakdown — never invents facts."""
    missing = tuple(sorted(set(match.missing_terms)))[:MAX_SUGGESTION_TERMS]
    corpus = _job_requirement_corpus(job)
    return TailoringSuggestions(
        missing_terms=missing,
        unmet_requirements=_unmet_requirements(match),
        suggested_skill_terms=_skill_terms(missing, corpus),
        guidance=_guidance_for(match),
    )


def _fingerprint_experience(doc: ResumeContent) -> tuple[tuple[str, ...], ...]:
    return tuple(
        sorted(
            (
                _normalize(entry.company),
                _normalize(entry.role),
                entry.start,
                entry.end or "",
                "present" if entry.present else "ended",
                _normalize(entry.location or ""),
            )
            for entry in doc.experience
        )
    )


def _fingerprint_education(doc: ResumeContent) -> tuple[tuple[str, ...], ...]:
    return tuple(
        sorted(
            (
                _normalize(entry.institution),
                _normalize(entry.degree),
                _normalize(entry.field_of_study or ""),
                entry.start or "",
                entry.end or "",
            )
            for entry in doc.education
        )
    )


def _fingerprint_certifications(doc: ResumeContent) -> tuple[tuple[str, ...], ...]:
    return tuple(
        sorted(
            (
                _normalize(entry.name),
                _normalize(entry.issuer or ""),
                str(entry.year or ""),
            )
            for entry in doc.certifications
        )
    )


def _fingerprint_languages(doc: ResumeContent) -> tuple[tuple[str, ...], ...]:
    return tuple(sorted((_normalize(entry.name),) for entry in doc.languages))


def _fingerprint_projects(doc: ResumeContent) -> tuple[tuple[str, ...], ...]:
    return tuple(
        sorted(
            (
                _normalize(project.slug),
                _normalize(project.repo_url or ""),
                _normalize(project.demo_url or ""),
            )
            for project in doc.projects
        )
    )


def _fingerprint_links(doc: ResumeContent) -> tuple[str, ...]:
    return tuple(sorted(_normalize(link.url) for link in doc.basics.links))


def validate_tailored_resume(
    base: ResumeContent,
    candidate: ResumeContent,
) -> tuple[str, ...]:
    """Anti-fabrication guard: return violation codes for an LLM draft.

    A tailored resume may reorder sections, reword summary/bullets, and
    retag skills — it must not alter identity or factual anchors. Every
    check compares normalized fingerprints so cosmetic edits pass.
    """
    violations: list[str] = []
    if candidate.locale != base.locale:
        violations.append("locale_changed")
    if _normalize(candidate.basics.full_name) != _normalize(base.basics.full_name):
        violations.append("name_changed")
    violations.extend(_fingerprint_violations(base, candidate))
    if not candidate.summary.strip() and base.summary.strip():
        violations.append("summary_removed")
    return tuple(sorted(set(violations)))[:MAX_TAILORING_VIOLATIONS]


def _fingerprint_violations(base: ResumeContent, candidate: ResumeContent) -> list[str]:
    checks = (
        ("links_changed", _fingerprint_links),
        ("experience_entries_changed", _fingerprint_experience),
        ("education_changed", _fingerprint_education),
        ("certifications_changed", _fingerprint_certifications),
        ("languages_changed", _fingerprint_languages),
        ("projects_changed", _fingerprint_projects),
    )
    return [code for code, fingerprint in checks if fingerprint(candidate) != fingerprint(base)]


def guard_report(
    violations: Iterable[str],
) -> dict[str, object]:
    """Serializable guard outcome stored in version ``meta``."""
    codes = tuple(sorted(set(violations)))
    return {"passed": not codes, "violations": list(codes)}

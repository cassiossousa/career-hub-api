"""Apply-run proposal helpers: deterministic cover letter + artifact previews.

Split from ``apply_processor.py`` to keep the worker pipeline under the
module length cap. These produce the reviewable packet a human approves —
they never submit anything to the ATS (ADR 0032/0037).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from job_tracker_api.domain.apply_answers import (
    TEMPLATE_ANSWER_CONFIDENCE,
    is_cover_letter_upload,
    propose_cover_letter_uploads,
)
from job_tracker_api.domain.apply_artifacts import (
    RESUME_CONTENT_TYPE,
    cover_letter_template,
    submission_files,
)
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ProposedAnswer,
)
from job_tracker_api.domain.cover_letters import CoverLetter
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.portfolio_content import PortfolioBasics
from job_tracker_api.domain.profile_facts import ProfileFact
from job_tracker_api.domain.resumes import Resume, ResumeContent


@dataclass(frozen=True, slots=True)
class ProposalInputs:
    """Per-run documents shared by answer resolution and letter drafting."""

    facts: Sequence[ProfileFact]
    resume: Resume | None
    cover_letter: CoverLetter | None
    basics: PortfolioBasics


@dataclass(frozen=True, slots=True)
class TemplateLetterRequest:
    """Inputs for the deterministic cover-letter fallback."""

    job: Job
    fields: Sequence[ApplyFormField]
    answers: dict[str, ProposedAnswer]
    resume_content: ResumeContent | None
    basics: PortfolioBasics


def template_cover_letter(request: TemplateLetterRequest) -> str | None:
    """Deterministic letter when the form asks for one and no LLM draft exists."""
    if not any(
        is_cover_letter_upload(field) and field.key not in request.answers
        for field in request.fields
    ):
        return None
    letter = cover_letter_template(
        job=request.job, resume=request.resume_content, basics=request.basics
    )
    propose_cover_letter_uploads(
        request.fields,
        request.answers,
        source=ApplyAnswerSource.TEMPLATE,
        confidence=TEMPLATE_ANSWER_CONFIDENCE,
    )
    return letter


def template_letter(
    job: Job,
    fields: Sequence[ApplyFormField],
    answers: dict[str, ProposedAnswer],
    docs: ProposalInputs,
) -> str | None:
    """Template-letter fallback over the run's resolved proposal inputs."""
    return template_cover_letter(
        TemplateLetterRequest(
            job=job,
            fields=fields,
            answers=answers,
            resume_content=docs.resume.content if docs.resume else None,
            basics=docs.basics,
        )
    )


def artifact_previews(
    resume: ResumeContent | None, cover_letter: CoverLetter | None
) -> dict[str, dict[str, str]]:
    """Snapshot the attachment previews the reviewer approves."""
    return {
        name: {"contentType": RESUME_CONTENT_TYPE, "text": data.decode("utf-8")}
        for name, data in submission_files(resume=resume, cover_letter=cover_letter).items()
    }


__all__ = [
    "ProposalInputs",
    "TemplateLetterRequest",
    "artifact_previews",
    "template_cover_letter",
    "template_letter",
]

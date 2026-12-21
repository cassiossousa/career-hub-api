"""Attachment renderers for apply runs.

Generates the plain-text payloads the human attaches when submitting
manually on the employer site: ``resume.txt`` (rendered from the resume
JSON document) and ``cover_letter.txt``. Kept separate from
``apply_answers`` so answer resolution stays focused on field mapping.
See ADR 0029 and ADR 0032.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from job_tracker_api.domain.apply_forms import COVER_LETTER_FILENAME, RESUME_FILENAME
from job_tracker_api.domain.content_tokens import (
    resolve_content_tokens,
    resolve_tokens_text,
)
from job_tracker_api.domain.cover_letters import CoverLetter
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.portfolio_content import (
    PortfolioBasics,
    PortfolioLinkKind,
)
from job_tracker_api.domain.resumes import ResumeContent

RESUME_CONTENT_TYPE = "text/plain"
_RESUME_TEXT_MAX_CHARS = 30_000


def _resolve_on(today: date | None) -> date:
    return today if today is not None else datetime.now(UTC).date()


def _experience_lines(content: ResumeContent) -> list[str]:
    lines: list[str] = []
    for entry in content.experience:
        period = f"{entry.start} - {entry.end or 'present'}"
        lines.append(f"{entry.role} @ {entry.company} ({period})")
        if entry.location:
            lines.append(f"Location: {entry.location}")
        lines.extend(f"- {bullet.text}" for bullet in entry.bullets)
        lines.append("")
    return lines


def _education_lines(content: ResumeContent) -> list[str]:
    lines: list[str] = []
    for entry in content.education:
        period = " - ".join(part for part in (entry.start, entry.end) if part)
        suffix = f" ({period})" if period else ""
        field = entry.field_of_study or ""
        lines.append(f"{entry.degree}, {field} - {entry.institution}{suffix}".replace(", ,", ","))
        if entry.details:
            lines.append(entry.details)
    return lines


def _skills_lines(content: ResumeContent) -> list[str]:
    return [f"{group.category}: {', '.join(group.items)}" for group in content.skill_groups]


def _certification_lines(content: ResumeContent) -> list[str]:
    lines: list[str] = []
    for entry in content.certifications:
        parts = [entry.name]
        if entry.issuer:
            parts.append(entry.issuer)
        if entry.year is not None:
            parts.append(str(entry.year))
        lines.append(" - ".join(parts))
    return lines


def _project_lines(content: ResumeContent) -> list[str]:
    lines: list[str] = []
    for project in content.projects:
        lines.append(project.title)
        lines.append(project.summary)
        if project.repo_url:
            lines.append(project.repo_url)
    return lines


def _language_lines(content: ResumeContent) -> list[str]:
    return [
        f"{language.name} ({language.proficiency})" if language.proficiency else language.name
        for language in content.languages
    ]


def _section(title: str, lines: list[str]) -> list[str]:
    if not lines:
        return []
    return ["", title, *lines, ""]


def resume_to_text(content: ResumeContent, *, today: date | None = None) -> str:
    """Render the resume JSON document as plain text for manual attachment."""
    content = resolve_content_tokens(content, today=_resolve_on(today))
    basics = content.basics
    lines: list[str] = [basics.full_name]
    if basics.headline:
        lines.append(basics.headline)
    contact = [part for part in (basics.location,) if part]
    contact.extend(link.url for link in basics.links)
    if contact:
        lines.append(" | ".join(contact))
    lines.append("")
    lines.append("SUMMARY")
    lines.append(content.summary)
    lines.extend(_section("EXPERIENCE", _experience_lines(content)))
    lines.extend(_section("EDUCATION", _education_lines(content)))
    lines.extend(_section("SKILLS", _skills_lines(content)))
    lines.extend(_section("CERTIFICATIONS", _certification_lines(content)))
    lines.extend(_section("PROJECTS", _project_lines(content)))
    lines.extend(_section("LANGUAGES", _language_lines(content)))
    text = "\n".join(lines).strip()
    return text[:_RESUME_TEXT_MAX_CHARS]


_TEMPLATE_BULLET_COUNT = 3


def _letter_signature(basics: PortfolioBasics) -> str:
    lines = [basics.full_name]
    contact = [
        link.url.removeprefix("mailto:") if link.kind is PortfolioLinkKind.EMAIL else link.url
        for link in basics.links
    ]
    if contact:
        lines.append(" | ".join(contact))
    return "\n".join(lines)


def _experience_paragraph(resume: ResumeContent) -> str | None:
    if not resume.experience:
        return None
    entry = resume.experience[0]
    if not entry.bullets:
        return f"In my most recent role, I worked as {entry.role} at {entry.company}."
    lines = [f"In my most recent role as {entry.role} at {entry.company}, I:"]
    lines.extend(f"- {bullet.text}" for bullet in entry.bullets[:_TEMPLATE_BULLET_COUNT])
    return "\n".join(lines)


def cover_letter_template(
    *,
    job: Job,
    resume: ResumeContent | None,
    basics: PortfolioBasics,
    today: date | None = None,
) -> str:
    """Deterministic cover-letter draft for runs without an LLM.

    Assembles a plain-text letter from the job posting, the resume
    summary/experience, and the portfolio basics. It is a starting
    point the human edits during review — never submitted automatically.
    """
    on = _resolve_on(today)
    basics = resolve_content_tokens(basics, today=on)
    if resume is not None:
        resume = resolve_content_tokens(resume, today=on)
    interest = f"I am writing to express my interest in the {job.title} position at {job.company}."
    if basics.headline:
        interest += f" {basics.headline.strip().rstrip('.')}."
    paragraphs = [interest]
    if resume is not None:
        if resume.summary:
            paragraphs.append(resume.summary.strip())
        experience = _experience_paragraph(resume)
        if experience is not None:
            paragraphs.append(experience)
    paragraphs.append(
        f"I would welcome the opportunity to discuss how my experience "
        f"can contribute to {job.company}."
    )
    return "\n\n".join([*paragraphs, _letter_signature(basics)])


def submission_files(
    *,
    resume: ResumeContent | None,
    cover_letter: CoverLetter | None,
    today: date | None = None,
) -> dict[str, bytes]:
    """Generate attachment payloads keyed by their proposed-answer filename.

    Used for the review snapshot shown to the human before they submit
    manually — nothing here is ever posted to an ATS.
    """
    on = _resolve_on(today)
    files: dict[str, bytes] = {}
    if resume is not None:
        files[RESUME_FILENAME] = resume_to_text(resume, today=on).encode("utf-8")
    if cover_letter is not None:
        body = resolve_tokens_text(cover_letter.body_text, today=on)
        files[COVER_LETTER_FILENAME] = body.encode("utf-8")
    return files

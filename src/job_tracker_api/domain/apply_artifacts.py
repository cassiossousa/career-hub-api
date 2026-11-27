"""Attachment renderers for apply runs.

Generates the plain-text payloads the human attaches when submitting
manually on the employer site: ``resume.txt`` (rendered from the resume
JSON document) and ``cover_letter.txt``. Kept separate from
``apply_answers`` so answer resolution stays focused on field mapping.
See ADR 0029 and ADR 0032.
"""

from __future__ import annotations

from job_tracker_api.domain.cover_letters import CoverLetter
from job_tracker_api.domain.resumes import ResumeContent

RESUME_FILENAME = "resume.txt"
COVER_LETTER_FILENAME = "cover_letter.txt"
RESUME_CONTENT_TYPE = "text/plain"
_RESUME_TEXT_MAX_CHARS = 30_000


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
    return [f"{group.category.value}: {', '.join(group.items)}" for group in content.skill_groups]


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


def resume_to_text(content: ResumeContent) -> str:
    """Render the resume JSON document as plain text for manual attachment."""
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


def submission_files(
    *,
    resume: ResumeContent | None,
    cover_letter: CoverLetter | None,
) -> dict[str, bytes]:
    """Generate attachment payloads keyed by their proposed-answer filename.

    Used for the review snapshot shown to the human before they submit
    manually — nothing here is ever posted to an ATS.
    """
    files: dict[str, bytes] = {}
    if resume is not None:
        files[RESUME_FILENAME] = resume_to_text(resume).encode("utf-8")
    if cover_letter is not None:
        files[COVER_LETTER_FILENAME] = cover_letter.body_text.encode("utf-8")
    return files

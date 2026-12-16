"""Prompt construction for LLM resume tailoring.

The prompt carries the job opening, the deterministic suggestions, and the
current resume document, and demands a single JSON object shaped like
``ResumeContent.to_dict()``. Instructions forbid every fabrication vector
the domain guard checks: identity, employers, dates, education,
certifications, languages, projects, and contact links are frozen.
"""

from __future__ import annotations

import json

from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.resume_tailoring import TailoringSuggestions
from job_tracker_api.domain.resumes import ResumeContent

JOB_DESCRIPTION_PROMPT_MAX = 6000
RESUME_PROMPT_MAX_CHARS = 60_000

_SYSTEM = """\
You are a resume tailoring assistant. You rewrite ONE existing resume
JSON document so it better matches a specific job opening.

Hard rules — violating any of them makes the output unusable:
- Reorder sections, reword the summary and bullet text, and retag
  existing skill tags only where truthful.
- NEVER add, remove, or alter: the candidate name, employers, roles,
  dates, locations of experience, education entries, certifications,
  languages, projects (including their links), or contact links.
- NEVER invent employers, metrics, tools, or achievements that are not
  already implied by the existing bullets.
- Keep the same top-level "locale" value.

Output contract:
- Respond with ONE JSON object and nothing else: {"document": {...}}.
- "document" must use the exact same keys as the input document
  (snake_case): locale, summary, basics, experience, education,
  skill_groups, certifications, projects, languages.
- Keep every array entry count and every factual field identical to the
  input; only wording, ordering, and skill tags may change.
"""


def build_resume_tailoring_prompt(
    *,
    job: Job,
    base: ResumeContent,
    suggestions: TailoringSuggestions,
) -> tuple[str, str]:
    """Return ``(system, user)`` for one tailoring completion."""
    description = job.description[:JOB_DESCRIPTION_PROMPT_MAX]
    document_json = json.dumps(base.to_dict(), ensure_ascii=False)
    if len(document_json) > RESUME_PROMPT_MAX_CHARS:
        document_json = document_json[:RESUME_PROMPT_MAX_CHARS]
    payload = {
        "job": {
            "title": job.title,
            "company": job.company,
            "location": job.location,
            "remote": job.remote,
            "description": description,
            "requirements": [req.text for req in job.requirements],
        },
        "suggestions": {
            "missing_terms": list(suggestions.missing_terms),
            "suggested_skill_terms": list(suggestions.suggested_skill_terms),
            "unmet_requirements": [req.text for req in suggestions.unmet_requirements],
            "guidance": [code.value for code in suggestions.guidance],
        },
        "resume_document": json.loads(document_json),
    }
    user = "Tailor the resume document below for this job opening.\n\n" + json.dumps(
        payload, ensure_ascii=False
    )
    return _SYSTEM, user

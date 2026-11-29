"""Generic application checklist for apply runs without an inspectable form.

When the ATS adapter cannot read the employer's form (unsupported provider
or an empty inspection), the run still needs *something* for the human to
fill in by hand. ``GENERIC_FORM_FIELDS`` is a canonical checklist covering
the questions nearly every application asks; keys and labels are chosen so
the deterministic resolver (``apply_answer_slots``/``apply_answers``) maps
each field onto its canonical slot, and the file fields onto the generated
resume/cover-letter attachments.

Every field is ``required=False`` on purpose: this is an advisory packet,
not a validated form — the approve gate must never block a run just because
a profile fact or resume link is missing. See
``.agents/context/0037-generic-apply-checklist.md``.
"""

from __future__ import annotations

from job_tracker_api.domain.apply_forms import (
    ApplyFormField,
    ApplyFormFieldKind,
    AtsInspection,
)

_PERSONAL = "Personal information"
_LINKS = "Links"
_ELIGIBILITY = "Eligibility"
_ATTACHMENTS = "Attachments"
_EQUAL_OPPORTUNITY = "Equal opportunity"
_QUESTIONS = "Questions"


def _text(key: str, label: str, *, section: str) -> ApplyFormField:
    return ApplyFormField(key=key, label=label, section=section)


GENERIC_FORM_FIELDS: tuple[ApplyFormField, ...] = (
    # Personal information — keys/labels hit the first_name/last_name/
    # full_name/email/phone/location canonical slots.
    _text("first_name", "First name", section=_PERSONAL),
    _text("last_name", "Last name", section=_PERSONAL),
    _text("full_name", "Full name", section=_PERSONAL),
    _text("email", "Email address", section=_PERSONAL),
    _text("phone", "Phone number", section=_PERSONAL),
    _text("location", "City or location", section=_PERSONAL),
    # Links — linkedin/github/website slots resolve from resume basics.
    _text("linkedin", "LinkedIn profile URL", section=_LINKS),
    _text("github", "GitHub profile URL", section=_LINKS),
    _text("website", "Portfolio or personal website URL", section=_LINKS),
    # Eligibility — canonical slots resolved from profile facts only;
    # deliberately TEXT (not select) so free-text fact values never trip
    # the option-membership check and paste cleanly into real selects.
    _text(
        "work_authorization",
        "Are you authorized to work in this country?",
        section=_ELIGIBILITY,
    ),
    _text(
        "sponsorship",
        "Will you now or in the future require visa sponsorship?",
        section=_ELIGIBILITY,
    ),
    _text("relocation", "Are you willing to relocate?", section=_ELIGIBILITY),
    _text("start_date", "Earliest start date", section=_ELIGIBILITY),
    _text("salary_expectation", "Salary expectations", section=_ELIGIBILITY),
    # Attachments — file answers map to the generated resume.txt /
    # cover_letter.txt artifacts via the standard file-field rules.
    ApplyFormField(
        key="resume",
        label="Resume",
        kind=ApplyFormFieldKind.FILE,
        section=_ATTACHMENTS,
    ),
    ApplyFormField(
        key="cover_letter",
        label="Cover letter",
        kind=ApplyFormFieldKind.FILE,
        section=_ATTACHMENTS,
    ),
    # Equal opportunity — voluntary self-ID; facts may fill, else blank.
    _text("pronouns", "Pronouns", section=_EQUAL_OPPORTUNITY),
    _text("gender", "Gender", section=_EQUAL_OPPORTUNITY),
    _text("ethnicity", "Ethnicity or race", section=_EQUAL_OPPORTUNITY),
    _text("veteran_status", "Veteran status", section=_EQUAL_OPPORTUNITY),
    _text("disability_status", "Disability status", section=_EQUAL_OPPORTUNITY),
    # Free-text prompts — no canonical slot, so the LLM drafter may propose
    # answers (still human-reviewed) when configured.
    ApplyFormField(
        key="why_us",
        label="Why do you want to work here?",
        kind=ApplyFormFieldKind.TEXTAREA,
        section=_QUESTIONS,
    ),
    ApplyFormField(
        key="additional_information",
        label="Is there anything else you would like to share?",
        kind=ApplyFormFieldKind.TEXTAREA,
        section=_QUESTIONS,
    ),
)


def generic_inspection() -> AtsInspection:
    """The synthetic form used when no real ATS form could be inspected."""
    return AtsInspection(fields=GENERIC_FORM_FIELDS)

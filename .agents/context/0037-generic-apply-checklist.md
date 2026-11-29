# ADR 0037 — Generic apply checklist for uninspectable forms

## Status

Accepted (2026-11-29)

## Context

ADR 0030 scoped ATS inspection to providers with documented public form
APIs (Greenhouse, Workable). Every other provider — Lever, Ashby,
SmartRecruiters, Workday-style career pages, LinkedIn, `generic`,
`unknown`, and plain email applications — raised `AtsUnsupportedError`
and parked the run at `needs_human` with **no form fields, no proposed
answers, and no artifacts**. For the reviewer that was a dead end: the
"almost apply" packet the pipeline exists to produce simply did not
exist for most jobs.

Submission is already manual for every provider (ADR 0032), so the
review packet — not the submission — is the product. A human filling an
employer's form by hand needs exactly the same inputs whether or not we
could scrape the form's schema.

## Decision

- `domain/apply_generic_form.py` defines `GENERIC_FORM_FIELDS`, a
  canonical ~23-field checklist covering what nearly every application
  asks: personal information, links, eligibility (work authorization,
  sponsorship, relocation, start date, salary), resume/cover-letter
  uploads, voluntary EEO self-ID, and two free-text prompts.
- Keys and labels are chosen so the existing deterministic resolver
  (`apply_answer_slots`/`apply_answers`) maps each field onto its
  canonical slot and the file fields onto the generated attachments —
  no new resolution logic. Eligibility fields are `TEXT`, not `select`,
  so free-text fact values never trip the option-membership check and
  paste cleanly into whatever control the real form uses.
- **Every generic field is `required=False`.** The checklist is advisory:
  the approve gate must never block a run because a profile fact or
  resume link is missing — the human is the validator.
- `ApplyRunProcessor._inspect_run` catches `AtsUnsupportedError` and
  also treats an inspection returning zero fields as a fallback case,
  returning `generic_inspection()`. The run proceeds through the normal
  `_propose` pipeline (facts → resume/portfolio basics → LLM drafts →
  deterministic cover-letter template → artifact snapshots) and parks at
  `ready_for_review` like any other run.
- Fallback runs carry `result={"formSource": "generic"}` so the review
  UI can explain that the employer's real form could not be read.
  `ApplyRunReviewer._mark_submitted` now **merges** `result` instead of
  overwriting it, so `formSource` survives the terminal transition
  alongside `submittedBy`.
- `needs_human` remains in the state machine for genuinely blocked runs
  (e.g. CAPTCHA fields); it is no longer the unsupported-provider
  parking spot.

## Consequences

- Every application can now produce an "almost apply" packet: enqueue →
  review/edit/copy answers → fill the employer's form by hand →
  `mark_submitted` advances `saved → applied` with the usual events and
  resume freeze.
- The generic checklist is only as good as the profile data behind it —
  sparse facts yield sparse answers, which the reviewer completes by
  hand. That is the intended degradation, not a bug.
- The LLM drafter sees only the two free-text prompts as candidates
  (canonical slots stay fact-or-blank per ADR 0031), keeping prompt cost
  and hallucination surface minimal.
- Adding/removing checklist fields is a domain-template change with no
  contract impact; the frontend renders whatever `formFields` arrive.

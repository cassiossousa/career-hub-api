# ADR 0029 — Apply-run state machine and worker boundary

## Status

Accepted (2026-12-12). **Partially superseded by ADR 0032 (2026-11-27):**
automated ATS submission was removed — `approved` runs now park for a
manual human submit recorded via `mark_submitted`; the `submitting`
status, `claim_approved`, and `submit_next` no longer exist.
**Extended by ADR 0039:** `awaiting_fill`/`filling`/`filled` statuses,
`fill_with_extension` review action, and the `fill-plan`/`fill-claim`/
`fill-report` endpoints drive the Almost Apply browser extension —
submission still stays manual (`filled` → `mark_submitted`).

## Context

The auto-apply megaplan (Phase 2) adds a queue that turns a `saved`
application into a submitted one: inspect the employer's form, propose
answers from profile facts + resume/portfolio data, let a human review,
then submit. Two hard requirements shaped the design:

1. **A human must see exactly what will be sent before anything leaves
   the machine.** Auto-submitting blind is unacceptable; every run parks
   at `ready_for_review`.
2. **Workers and the API must share one code path.** Duplicating
   inspect/submit logic between an endpoint and a background process
   guarantees drift.

## Decision

- `apply_runs` table: one row per attempt with `application_id`/`job_id`
  FKs, `status`, `provider`, `form_fields`/`proposed_answers`/`result`/
  `artifacts` JSONB, `attempt`, `error`, `submitted_at`, timestamps.
  A **partial unique index** on `application_id` over the active statuses
  (`queued|inspecting|ready_for_review|approved|submitting|needs_human`)
  enforces one active run per application at the database level — the
  service check is the friendly error, the index is the backstop.
- Statuses form an explicit state machine in `domain/apply_runs.py`
  (`can_transition`/`require_transition`): `queued → inspecting →
  ready_for_review → approved → submitting → submitted`, with `failed`,
  `skipped`, and `needs_human` as the non-happy exits. `needs_human` can
  return to `queued` (retry) or `ready_for_review` (edit-then-review).
  Illegal edges raise `InvalidApplyRunTransitionError` → 409.
- API surface: `POST /api/applications/{id}/apply` (enqueue, 201),
  `GET /api/apply-runs[?status&applicationId&limit&offset]`,
  `GET /api/apply-runs/{id}`, `PATCH /api/apply-runs/{id}` (review:
  `approve|reject|edit|retry` + optional answer overrides), and
  `GET /api/apply-runs/{id}/artifacts/{name}` (stored attachment
  previews). All Bearer-auth, `extra="forbid"`, camelCase.
- `apply_worker.py` (`python -m job_tracker_api.apply_worker
  [--interval N]`) is a sibling of `ingestion_worker`: it drains
  `queued` runs via `claim_queued` and `approved` runs via
  `claim_approved` — both `SELECT … FOR UPDATE SKIP LOCKED` so multiple
  workers never double-claim — committing after each run so a crash
  loses at most the in-flight row's outcome (it stays claimed until the
  next transition writes a terminal/review state).
- Both worker steps live in `ApplyRunService` (`inspect_next`,
  `submit_next`); the API never calls them. Review decisions live in
  `services/apply_review.py` (`ApplyRunReviewer`) so the service file
  stays under the module cap.
- On successful submit the application advances `saved → applied`
  (`applied_at` stamped, resume frozen via `mark_submitted`) and both a
  `STATUS_CHANGED` and `APPLY_SUBMITTED` event are appended — auto-apply
  is a first-class pipeline transition, not a side channel.
- `artifacts` stores a **review snapshot**: at inspect time the service
  renders the attachment payloads (`resume.txt` plain-text resume,
  `cover_letter.txt`) into JSONB so the reviewer sees exactly what was
  proposed. Submission regenerates files live at submit time — a resume
  edited after approval is sent in its current form, which is the
  intended semantics (approve the answers, not a frozen document).
- ATS attachments are **plain text**, not PDF: `resume_to_text` renders
  the resume JSON deterministically. This deviates from ADR 0027's
  "reuse the print pipeline for PDF bytes" note — plain text is accepted
  by every ATS file field we target, avoids a headless-browser PDF
  dependency in the worker, and keeps submissions diffable in tests.
  PDF attachments can be added later behind the same `AtsFile` seam.

## Consequences

- Answer resolution is deterministic first: `domain/apply_answers.py`
  maps canonical fact keys and resume/portfolio fields onto form-field
  text via normalized substring/slot matching. Unmapped **required**
  fields produce `needs_human` rather than a guessed answer; the LLM
  fallback is Phase 3 behind a domain Protocol.
- `sensitivity=pii` facts are still only metadata — Phase 2 treats all
  resolved answers as review-gated anyway, which satisfies ADR 0027's
  requirement without a separate PII gate.
- The worker needs outbound HTTPS to ATS endpoints; compose exposes it
  as an opt-in `apply` profile (`docker compose --profile apply up
  apply-worker`, `APPLY_INTERVAL_SECONDS`). No Render service yet —
  same posture as the ingestion worker until Phase 4 hardening.
- Query budget: claim queries are single-statement `FOR UPDATE SKIP
  LOCKED`; inspect/submit add bounded fact/resume/cover-letter/portfolio
  reads per run.

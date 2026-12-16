# ADR 0039 — Browser-extension fill-assist ("Almost Apply")

## Status

Accepted (2026-12-05)

## Context

ADR 0032 removed automated ATS submission: inspection + proposed
answers + a human submit on the employer's site is the honest scope.
But for ATSes whose application form is a multi-page JavaScript wizard
(Sólides' `perfil.vagas.solides.com.br/curriculo` is the first), even the
"fill it yourself" step is tedious — the human re-types every answer the
API already proposed.

ADR 0032 explicitly deferred browser automation (Playwright, ~430 MB,
anti-bot exposure, credential storage) as the only path to real
filling. A **browser extension** achieves the same outcome with none of
those costs: it runs inside the user's own already-logged-in browser,
uses the user's existing session cookies, and acts at human pace.

Two consumption modes share one payload: the extension autofills the
wizard, and a human can copy-paste the same answers manually (the
"less invasive" path).

## Decision

- The extension lives in a **separate repository** (`almost-apply`,
  WXT + React + TS, Firefox-first). It is a client of the API, not part
  of it — the API stays the single source of truth for runs, answers,
  and profile facts.
- New apply-run statuses extend the existing state machine:
  `ready_for_review|needs_human --fill_with_extension--> awaiting_fill
  --> filling --> filled --> submitted`. `filled` means "form complete
  up to the submit button"; `mark_submitted` accepts it alongside
  `approved`. All three new statuses are active (they block a second
  enqueue) — migration `0012_apply_fill` extends the partial unique
  index predicate.
- `ApplyProvider.SOLIDES` detects `*.solides.com.br` job URLs;
  `domain/apply_urls.py::apply_url_for` maps Sólides
  `{company}.vagas.solides.com.br/vaga/{id}` to the
  `perfil.vagas.solides.com.br/curriculo?vacancyId={id}` wizard URL.
- Three endpoints serve the extension and the copy-paste UI:
  - `GET /api/apply-runs/{id}/fill-plan` — run + `applyUrl` + flat
    canonical-slot value map (`domain/apply_answers.slot_values`),
    readable in any status.
  - `POST /api/apply-runs/{id}/fill-claim` — `awaiting_fill -> filling`,
    returns the same plan payload.
  - `POST /api/apply-runs/{id}/fill-report` — per-field
    filled/missed progress into `result.fillReport`; `done` ->
    `filled`, `blocker` -> `needs_human`.
- The extension **never clicks submit**. The human reviews the filled
  wizard in the browser and submits by hand, then `mark_submitted`
  records it — the ADR 0032 boundary is preserved exactly.
- `fill_with_extension` is a review action like `approve`: it runs the
  same required-field and option-membership checks, and persists any
  answer edits sent with it.

## Consequences

- No new backend dependencies; the fill driver is TypeScript in another
  repo, so Python gates are unaffected.
- The API key lives in the extension's `browser.storage.local` on the
  user's machine — same interim-auth caveat as the web app (ADR 0007).
- Sólides has no server-side form inspection (the wizard is
  login-gated), so runs keep the generic checklist
  (`apply_generic_form`) for review; the extension discovers real
  fields at runtime and matches them to canonical slots.
- Coverage telemetry accumulates in `result.fillReport` for later
  analysis; no new tables.

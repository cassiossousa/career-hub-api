# ADR 0033 — Deterministic cover-letter fallback (LLM optional)

## Status

Accepted (2026-12-12)

## Context

ADR 0031 made LLM drafting opt-in: with no `LLM_*` configuration the
drafter is absent and runs degrade to deterministic answers only. That
left one hole — a form with a required cover-letter upload and no
persisted letter produced an unanswerable file field, blocking approval
(`_missing_required`) and forcing `needs_human`. The product
requirement is that every LLM-dependent feature keeps working when no
LLM is connected.

## Decision

- `ApplyAnswerSource.TEMPLATE = "template"` marks answers produced by
  the deterministic fallback — distinct from `ai` so the review UI can
  label them honestly and `redraft` never touches them (only `ai`
  sources are LLM candidates).
- `cover_letter_template()` in `domain/apply_artifacts.py` renders a
  plain-text letter from data already in the run's scope: job title /
  company, portfolio basics (name, headline, links), resume summary,
  and the most recent experience entry (role, company, first three
  bullets). No network, no randomness, no LLM.
- `ApplyRunProcessor._propose` uses it as the baseline: when the form
  has an unanswered cover-letter upload, no letter is persisted, and no
  LLM draft was produced (unconfigured, budget exhausted, or gateway
  failure), the template letter fills the `cover_letter.txt` artifact
  and the upload fields are proposed with source `template` via the
  shared `propose_cover_letter_uploads` helper (also used by the LLM
  drafter for its `ai` proposals).
- An LLM draft still wins when available; a persisted cover letter
  always wins over both.

## Consequences

- Every apply run can reach `ready_for_review` with a complete,
  honest artifact set regardless of LLM configuration — the human
  review gate is unchanged; the template is a starting point, not a
  submission.
- The `template` enum value flows through the OpenAPI contract; the
  frontend labels it like any other answer source.
- `POST /api/apply-runs/{id}/redraft` still 409s without an LLM —
  there is nothing deterministic to "regenerate" for free-text
  answers; template answers are intentionally not redraft-eligible.
- Resume documents themselves were never LLM-generated (they are
  user-authored JSON), so no fallback was needed there.

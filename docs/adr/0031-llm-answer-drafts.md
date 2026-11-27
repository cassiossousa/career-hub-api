# ADR 0031 — LLM answer drafting for apply runs

## Status

Accepted (2026-12-12)

## Context

Phase 2's deterministic answer resolver covers canonical questions
(name, email, work authorization, salary, links, file uploads) but leaves
free-text fields — "why do you want to work here?", "additional
comments" — blank for the reviewer. Phase 3 adds an LLM fallback, under
the megaplan's hard rules: LLM output is never trusted (every answer is
human-reviewed before submit), PII never leaves the process for a
third party, cost is bounded by a killswitch, and the deterministic
gates stay green (LLM sits behind a domain `Protocol`, all tests stub it).

## Decision

- `domain/llm.py` defines `LlmGateway.complete(system, user, max_tokens)
  → LlmCompletion` (text + token accounting) and `LlmError`. No SDK
dependency: `infrastructure/llm.py` (`OpenAiCompatibleLlmGateway`)
  speaks the de-facto `/chat/completions` API over the existing
  `PoliteHttpClient`, so any OpenAI-compatible endpoint (OpenAI,
  OpenRouter, Ollama, vLLM) works via `LLM_BASE_URL`/`LLM_API_KEY`/
  `LLM_MODEL`.
- `ApplyAnswerSource.AI = "ai"` marks drafted answers; they carry
  `confidence = 0.6` and are editable/rejectable like any proposal.
- `services/apply_llm.py` (`ApplyAnswerDrafter`) runs **one batched
  completion per run** over `llm_candidate_fields` — unanswered
  TEXT/TEXTAREA controls only, capped at 20. Fields matching a
  canonical slot are excluded even when unanswered: an LLM guess on a
  legal/certification question is never acceptable, so those stay
  fact-or-blank. `ApplyCoverLetterDrafter` (subclass,
  `services/apply_llm_cover.py`) adds the cover-letter flow below;
  response parsing lives in `services/apply_llm_parse.py`.
- The prompt (`build_llm_draft_prompt`, pure domain) carries job
  title/company, field metadata, and **non-PII facts only** —
  `FactSensitivity.PII` entries are filtered before serialization.
- Every attempt appends an `apply_llm_draft` application event with
  `{run_id, model, prompt_sha256, tokens_in, tokens_out, drafted}` —
  the raw prompt is hashed, never stored (it contains candidate
  context). `ApplicationEventRepository.llm_tokens_since(since)` sums
  the JSONB payload for the monthly budget check; no new table.
- Budget killswitch: `LLM_MONTHLY_TOKEN_BUDGET <= 0` (or missing
  base URL/key/model) disables drafting entirely — the worker builds
  no drafter. Exhausted budget records an audited skip event and the
  run proceeds with deterministic answers only; LLM failures likewise
  degrade to unanswered fields, never to a failed run.
- Response parsing is strict-but-tolerant: only `{"answers": {key:
  value}}` entries whose keys are actual candidate fields are kept;
  non-string/empty values and unknown keys are dropped, values are
  truncated to `ANSWER_VALUE_MAX_LENGTH`.
- Cover-letter drafting (same gateway, same monthly budget): when the
  application has no persisted cover letter and the form has an
  unanswered cover-letter file field, `maybe_draft_cover_letter` makes
  one extra completion (job + non-PII facts + bounded resume excerpt,
  `target: "cover_letter"` in the audit payload). The letter is NOT
  persisted to the cover-letter document — it lives only in the run's
  `artifacts` preview (`cover_letter.txt`), the file field is proposed
  with source `ai`, and `_submission_files` falls back to that reviewed
  text at submit time. A persisted letter always wins.
- `POST /api/apply-runs/{id}/redraft` lets a reviewer regenerate AI
  drafts while a run sits in `ready_for_review`/`needs_human`. The
  optional `{fieldKey}` body narrows the redraft to a single form
  field; omitted or ineligible keys are a no-op that returns the run
  unchanged.
  `ApplyAnswerDrafter.redraft` treats every non-`ai`/`none` answer as
  protected, re-drafts the remaining eligible fields, and drops prior
  AI drafts on candidate fields wholesale — fields the model omits lose
  their draft rather than keeping a stale one. AI-sourced file answers
  (e.g. the drafted cover letter) are not LLM candidates and survive.
  The status is unchanged; when the drafter is not configured the route
  returns 409. Every redraft is audited by the same `apply_llm_draft`
  event (token counts included), so regenerations count against the
  monthly budget like first-pass drafts.

## Consequences

- Free-text coverage improves without weakening the review gate —
  `ai` answers are visually distinct and always editable.
- Cost is bounded twice: per-run field cap + monthly token budget read
  from the audit table itself.
- Provider lock-in is nil (env-configured OpenAI-compatible endpoint);
  swapping providers is a config change, not a code change.
- Deferred to later Phase 3 slices: deterministic resume-tailoring
  suggestions and the Playwright browser fallback (needs its own ADR +
  dependency approval).

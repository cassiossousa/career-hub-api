# ADR 0032 — Manual-submit failsafe for apply runs

## Status

Accepted (2026-11-27)

## Context

Phase 2/3 built the apply pipeline as inspect → review → submit, with
the Greenhouse adapter as the only working submit path. Provider
research for the remaining ATSes showed automated submission is not
viable over plain HTTP: Ashby runs reCAPTCHA Enterprise, Workable runs
Cloudflare Turnstile, Lever requires a per-account API key and its
public API does not expose custom questions, and SmartRecruiters
requires employer OAuth. The only path to real auto-submit for those
providers is browser automation (Playwright), which adds a ~430 MB
dependency, still trips anti-bot checks, and sits badly next to ATS
terms of service.

An "approve & submit" UX that only works for one provider is a
misleading product surface: reviewers approve answers believing a
submission happens, while most runs would park at `needs_human`
anyway. The honest scope is inspect → proposed answers → human submits
on the employer's site.

## Decision

- The submit path is removed entirely. `AtsGateway` keeps only
  `inspect`; `AtsFile`, `AtsSubmitResult`, the processor's
  `submit_next`/`_submit_run`, and the `submitting` run status are
  deleted. Approved runs park at `approved` — there is no unattended
  submission path and no code path ever POSTs to an ATS.
- `ApplyReviewAction.MARK_SUBMITTED` is the new terminal review
  action: only `approved` runs qualify. It stamps the run `submitted`
  with `result.submittedBy = "manual"`, advances a `saved`
  application to `applied` (`applied_at` set, resume `submitted_at`
  stamped), and records `STATUS_CHANGED` + `APPLY_SUBMITTED` events —
  the same side effects the old submit path performed.
- Migration `0010_manual_submit` retires `submitting`: rows caught
  mid-status park at `needs_human`, and the active-run partial index
  drops `submitting` from its predicate.
- Inspect-only adapters (Greenhouse, Workable) keep their value —
  real form fields and proposed answers still reach the reviewer;
  `needs_human` now simply means "finish this one by hand" for
  unsupported providers.

## Consequences

- Coverage is honest: every provider gets the same review experience,
  and "submit" always means a human clicked submit on the employer
  site.
- The review UI must offer "mark submitted" on `approved` runs and a
  "fill manually" link to the job URL — frontend work tracked
  separately.
- If browser automation is ever revisited it returns as a new
  proposal (dependency approval + its own ADR), not a resurrection of
  this path.

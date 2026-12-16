# ADR 0030 — ATS adapter protocol and provider detection

## Status

Accepted (2026-12-12). **Partially superseded by ADR 0032 (2026-11-27):**
`AtsGateway.submit`, the Greenhouse submit adapter, and
`PoliteHttpClient.post_multipart` were removed — adapters are
inspect-only and every submission is manual. **Amended by ADR 0037
(2026-11-29):** unsupported providers no longer park at `needs_human` —
they fall back to the generic apply checklist and reach
`ready_for_review`.

## Context

Phase 2 needs to (a) discover an employer's application form and (b)
submit a filled one, across Greenhouse, Lever, Ashby, Workable,
SmartRecruiters, and unknown/custom ATSes. The megaplan's guiding rule:
**never guess endpoints** — a wrong submission is worse than no
submission.

## Decision

- `domain/apply_forms.py` defines the adapter contract:
  `AtsGateway.inspect(provider, url) → AtsInspection` (form fields with
  kind/required/options) and
  `AtsGateway.submit(provider, url, *, answers, files) → AtsSubmitResult`.
  `ApplyProvider` is a closed enum
  (`greenhouse|lever|ashby|workable|smartrecruiters|generic|unknown`);
  `detect_provider(url)` maps job URLs to providers by host.
- `infrastructure/ats/gateway.py` (`HttpAtsGateway`) dispatches on the
  provider. **Only providers with a documented public application API
  get real adapters** — `greenhouse` uses the public boards API
  (`boards-api.greenhouse.io/v1/boards/{board}/jobs/{id}`,
  `?questions=true` for inspect, multipart POST for submit), and
  `workable` uses the public form endpoint
  (`apply.workable.com/api/v1/jobs/{shortcode}/form`, inspect only —
  the hosted submit runs Cloudflare Turnstile, so Workable runs reach
  `ready_for_review` with real fields and park at `needs_human` on
  approval). Lever, Ashby, SmartRecruiters, generic, and unknown raise
  `AtsUnsupportedError`, which the service records as `needs_human` —
  an honest park, not a fabricated endpoint. Lever's posting API does
  not expose custom questions and its submit needs a per-account key;
  Ashby's public GraphQL inspect is disallowed by its robots.txt and
  its submit runs reCAPTCHA; SmartRecruiters submit requires OAuth.
- The Workable adapter extracts the shortcode from
  `apply.workable.com/{account}/j/{shortcode}[/apply]` URLs, maps the
  section/field JSON onto `ApplyFormField` (nested `group`/`complex`
  fields flatten to dotted keys with `parent / child` sections, and a
  child is only `required` when every ancestor group is required), and
  leaves `submit` unsupported — Turnstile blocks non-browser posts.
- The Greenhouse adapter extracts `(board, job_id)` from
  `boards.greenhouse.io`, `job-boards.greenhouse.io`, and
  `boards.eu.greenhouse.io` URLs, maps API question types onto
  `ApplyFormFieldKind` (text/textarea/select/multiselect/boolean/date/
  file/unknown), and submits answers as `multipart/form-data` where an
  answer value equal to a generated filename becomes the file part.
- HTTP goes through the existing `PoliteHttpClient` (robots.txt,
  per-host throttle, 429 backoff) extended with `post_multipart` — no
  new HTTP stack, no Playwright (that is Phase 3's generic fallback).
- `AtsFile` carries `(filename, content_type, data)`; the service maps
  proposed file-field answers (which store the *filename*) onto the
  generated attachments from `submission_files`.

## Consequences

- Coverage is intentionally narrow: only Greenhouse URLs can reach
  `submitted` today. Workable URLs reach `ready_for_review` with the
  real form (custom questions included) and park at `needs_human` on
  approval; every other detected provider parks at `needs_human`
  earlier, at inspect. All parks surface a clear error in the review
  UI.
- Adding a provider = one adapter module + one dispatch branch +
  fixtures; the domain contract does not change.
- Greenhouse's public API is undocumented-but-stable and unauthenticated;
  if it changes shape, `inspect` raises `AtsFetchError` → `failed`, and
  the run can be retried after a fix. Contract tests pin the request
  shape via `MockTransport`.
- No CAPTCHA/bot-detection handling exists yet — ATSes that serve
  interactive forms (Workday etc.) are Phase 3's Playwright path and
  will also land as `needs_human` until then.

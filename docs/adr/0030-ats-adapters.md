# ADR 0030 — ATS adapter protocol and provider detection

## Status

Accepted (2026-12-12)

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
  get real adapters** — currently `greenhouse` alone, using the public
  boards API (`boards-api.greenhouse.io/v1/boards/{board}/jobs/{id}`,
  `?questions=true` for inspect, multipart POST for submit). Lever,
  Ashby, Workable, SmartRecruiters, generic, and unknown all raise
  `AtsUnsupportedError`, which the service records as `needs_human` —
  an honest park, not a fabricated endpoint.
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

- Coverage is intentionally narrow in Phase 2: only Greenhouse URLs
  can reach `submitted` today. Every other detected provider parks at
  `needs_human` with a clear error, which the review UI surfaces.
- Adding a provider = one adapter module + one dispatch branch +
  fixtures; the domain contract does not change.
- Greenhouse's public API is undocumented-but-stable and unauthenticated;
  if it changes shape, `inspect` raises `AtsFetchError` → `failed`, and
  the run can be retried after a fix. Contract tests pin the request
  shape via `MockTransport`.
- No CAPTCHA/bot-detection handling exists yet — ATSes that serve
  interactive forms (Workday etc.) are Phase 3's Playwright path and
  will also land as `needs_human` until then.

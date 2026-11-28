# ADR 0035 — Resume document schema versioning and dry-run tailoring

## Status

Accepted (2026-12-12)

## Context

Two related needs surfaced together:

- **Document evolution**: the resume JSON document (`ResumeContent`)
  is the contract the PDF pipeline renders. ADR 0011 chose
  lock-not-versions for *content* history, but nothing versioned the
  document *shape* itself — a future format change would have no
  migration path for stored JSONB rows.
- **Per-job tailoring**: ADR 0033 deferred resume tailoring. The
  jobfit-style workflow wants deterministic suggestions always, plus an
  opt-in LLM rewrite previewed for human review — without mutating the
  portfolio basis or bypassing the submit lock.

An earlier draft of this work proposed a `resume_versions` table
(snapshot rows with accept/reject). That was rejected: versioning
belongs to the **template/schema**, not to each resume's content
history — the document itself should carry its schema version, and
per-application tailoring stays a dry-run preview persisted through
the existing `PUT /resume` path.

## Decision

- `domain/resume_schema.py` is the single source of truth for the
  resume document shape. `RESUME_SCHEMA_VERSION = 1`; stored documents
  carry `schema_version` (absent = legacy 0). `migrate_resume_document`
  upgrades stepwise in memory — `ResumeContent.from_dict` always yields
  the current version, so reads self-heal. `scripts/
  migrate_resume_schema.py [--dry-run]` rewrites stored rows explicitly.
  A document declaring a *newer* schema fails closed with
  `DomainValidationError` rather than misrendering.
- `api/schemas/resumes.py` exposes `schemaVersion` on the document
  (bounded `0..RESUME_SCHEMA_VERSION`).
- `domain/resume_tailoring.py` provides `suggest_tailoring` (pure,
  deterministic guidance from the runtime `MatchResult` — missing terms,
  unmet requirements, skill-term hints, guidance codes) and
  `validate_tailored_resume`, the anti-fabrication guard: a tailored
  document may reorder/reword/retag but must not change locale, name,
  contact links, experience entries (company/role/dates/location),
  education, certifications, languages, or projects.
- `services/resume_tailoring.py` `ResumeTailoringService`:
  - `GET /api/applications/{id}/tailoring` → suggestions only; always
    available, never calls an LLM.
  - `POST /api/applications/{id}/resume/tailor` → **dry run**: requires
    `saved` status + existing resume + configured drafter; returns the
    rewritten document + suggestions + guard report + audit meta. It
    persists **nothing** — the human reviews and saves via the existing
    `PUT /resume`, keeping the lock-on-submit rule (409
    `resume_locked`) and making every accepted document
    schema-versioned by construction.
- `services/resume_tailoring_llm.py` + `_prompts.py`: one batched
  completion returning strict `{"document": {...}}`; reuses
  `LlmGateway`, the shared monthly token budget (`llm_tokens_since`
  now sums `apply_llm_draft` **and** `resume_tailoring` events), and
  prompt-hash audit (never raw prompts). Every attempt — drafted,
  parse_failed, llm_error, budget_exhausted — appends a
  `resume_tailoring` application event.
- Config: `LLM_RESUME_TAILORING_ENABLED=false` — a separate opt-in on
  top of `llm_*` because resume documents contain contact PII.
  Deterministic suggestions work regardless.

## Consequences

- No new tables, no new persistence path, no migration — the pending-
  migration budget stays free.
- Guard violations are reported in the response (`guard.passed`,
  `guard.violations`) and the event timeline, not rejected — the human
  decides; the draft is never auto-applied.
- Bullet-level truth cannot be proven by structural guards; the review
  gate remains mandatory (same caveat as ADR 0033).
- `ResumePdfDocument` consumers get `schemaVersion`/`meta` passthrough
  on the frontend; rendering is unchanged.

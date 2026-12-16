# ADR 0010: Job-tracker domain model

Status: Accepted
Date: 2025-06-01
Amended by: ADR 0012 (portfolio `data` is now `{filters, documents:
{locale: doc}}` — per-locale documents with plain-string text fields);
ADR 0015 (`match_score` was dropped — scores are computed at request time
and never stored)

## Context

The API was rebuilt from a demo `messages` guestbook into the foundation of
the "Radar" — a private, single-user job tracker. The product concept
(Portuguese): the Radar searches job boards daily, compares postings against
the owner's resume, and records applications so the same job never appears
twice. Deliberate product decision: **the Radar never applies on the user's
behalf** — it prepares, filters, ranks, and tracks; the user decides and
applies on the company's site.

This phase delivers the storage/API foundation only: canonical portfolio,
job postings, deterministic match/filter fields, and application tracking.
Scrapers, ingestion workers, the matcher, and any auto-apply are explicitly
out of scope.

Prior art: the domain mirrors the author's `career-hub` portfolio (localized
content, experience bullets with resolved skill lists, grouped skills,
projects with repo/demo/topics). Requirement classification follows Wilson's
four-tier adherence model (proven / equivalent / partial / unproven) with
weights; scoring is deterministic Python, not an LLM call.

## Decision

Three aggregates, one Alembic migration (`0001_initial_job_tracker`;
history rewritten — the messages migration is gone):

- **`jobs`** — posting captured from a source (`gupy`, `solides`,
  `empregos_com_br`, `sine_bahia`, `casa_do_trabalhador`, `remote`,
  `google_jobs`, `manual`, `other`). Dedup key: `url`, or `(source,
  external_id)` when an external id exists — enforced by a service-level
  `find_by_dedup` check plus a unique constraint, surfaced as 409.
  `requirements` is a JSONB list of `{text, classification, weight}`;
  `filter_result` is writable now. `last_seen_at` supports scraper refresh;
  `posted_at` drives `maxAgeDays` filtering. (Match scores were originally
  a stored placeholder here — ADR 0015 replaced that with runtime-only
  deterministic scoring; the column no longer exists.)
- **`applications`** — pipeline `saved → applied → screening → interview →
  offer`, plus `rejected` / `withdrawn`. At most one application per job
  (unique `job_id`, 409 on conflict). Requires the portfolio singleton to
  exist (applications reference `portfolio_id`).
- **`portfolio`** — singleton row (id = 1) holding the JSONB profile:
  per-locale `documents` (basics, experience entries with per-bullet skill
  lists, grouped `skill_groups`, `projects`) plus shared `filters`
  (levels/areas/locations/remote_only) used by `GET /api/jobs?preset=profile`.
  See ADR 0012 for the per-locale document shape.

API surface (ADR 0007 governs transport): camelCase JSON, `extra="forbid"`,
strict scalars with boundary coercion for enums/ISO dates, bounded
pagination (`limit` ≤ 200, `offset` ≤ 1_000_000), `GET /api/jobs/stats`
aggregates for the dashboard.

## Rationale and prior art

- **Singleton portfolio via fixed id:** the domain has exactly one owner;
  a single-row table with `PUT` upsert avoids a settings/versioning layer
  we don't need yet (YAGNI; can be revisited if drafts are wanted).
- **Dedup at write time, not query time:** the "never show the same job
  twice" requirement is a data invariant, so it lives in a unique
  constraint + 409 rather than filter logic (postgres unique indexes are
  the standard tool; same pattern as Stripe idempotency keys).
- **JSONB for requirements/portfolio document:** shape is owned by the
  domain and versioned with the API contract; Postgres JSONB gives indexing
  if needed later without a schema migration per field (same trade-off as
  GitHub's `react-json-schema`-style flexible payloads and most modern
  Postgres-backed document stores).
- **Runtime match scoring instead of stored scores:** ADR 0015 superseded
  the original writable-placeholder plan — a stored score can go stale and
  invites trusting derived data; computing it per request keeps the
  invariant honest.

## Consequences

- `/api/messages` and its migration are gone for good; tests assert 404.
- Query-count budgets are asserted in integration tests (list ≤ 3 DML,
  create ≤ 4, stats ≤ 2) to keep the dashboard cheap.
- Future work (separate ADRs when built): scrapers/ingestion, filter
  statistics rollups, real user auth. (The deterministic matcher landed in
  ADR 0015.)

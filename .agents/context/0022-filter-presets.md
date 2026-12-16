# ADR 0022 — Job tags and saved filter presets

## Status

Accepted (2026-11).

## Context

The career-hub job tracker needs two cheap, client-facing conveniences:

1. **Job tags** — free-form labels on job postings (`remote`,
   `backend-team`, `priority`) so the FE can slice the list beyond the
   fixed enum filters (`source`, `level`, `area`, `location`).
2. **Saved filter presets** — named, reusable blobs of list-filter
   parameters the user can apply to `GET /api/jobs` or
   `GET /api/applications`.

Prior art: GitHub labels + saved searches, Linear saved filters, and
Jira filters — all store *parameters*, not executable queries. Presets
are dumb blobs; the client re-applies them to the existing query
parameters, so no new server-side filter semantics are introduced.

## Decision

### Job tags

- `jobs.tags TEXT[] NOT NULL DEFAULT '{}'` (PostgreSQL `ARRAY(Text)`),
  same pattern as `applications.tags` (ADR 0016).
- Normalization reuses `domain/validation.clean_tags`: lowercase slugs,
  sorted, deduplicated, max 20 entries of ≤40 chars, `TAG_PATTERN`
  enforced — invalid slugs are rejected at the domain boundary (422).
- `JobDraft.tags`, `JobPatch.tags`, `Job.tags`, and
  `JobFilter.tag` (singular, slug-validated) added; PATCH `tags: []`
  clears the set, omission leaves it unchanged.
- `GET /api/jobs?tag=<slug>` filters with `tags @> ARRAY[tag]`
  (GIN-less `contains`, matching the applications `tag=` convention).
- `POST /api/jobs`, `PATCH /api/jobs/{id}`, and `JobResponse` carry
  `tags`.

### Filter presets

- `filter_presets` table: `id`, `name TEXT UNIQUE`, `scope TEXT`
  (`jobs` | `applications`), `payload JSONB`, `created_at`, `updated_at`.
- `FilterPresetScope` StrEnum restricts scope; `FilterPresetDraft` /
  `FilterPresetPatch` validate payload keys against a per-scope
  whitelist (`JOBS_PAYLOAD_KEYS`, `APPLICATIONS_PAYLOAD_KEYS`) so a
  preset can never smuggle parameters the list endpoints don't
  understand.
- Payload values are restricted to JSON scalars (string ≤500 chars,
  int, bool, null, or list of strings) — ≤20 keys total. This keeps the
  blob boring and safe; the FE maps them onto query params.
- PATCH re-validates the *merged* scope+payload in the service, so
  changing `scope` can't strand keys that are invalid for the new
  scope, and a payload-only patch is validated against the existing
  scope.
- Name uniqueness is enforced by `uq_filter_presets_name`; violations
  surface as 409 `conflict` via `flush_translating_errors`.
- Endpoints: `GET|POST /api/filter-presets`,
  `GET|PATCH|DELETE /api/filter-presets/{id}` — bounded pagination
  (`limit`/`offset`), ordered by `(name, id)` for determinism, DELETE
  returns 204.

## Consequences

- Presets are storage-only; filter semantics stay in the existing list
  endpoints and the FE. A future "apply preset server-side" feature
  would need a payload→JobFilter/ApplicationFilter translator — out of
  scope here.
- DDL rides the pending `0004_application_depth` revision per ADR 0014.
- Match scoring is untouched: `tag` is a list filter only and never
  feeds the deterministic matcher.

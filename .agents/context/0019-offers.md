# ADR 0019 — Offers and compensation

## Status

Accepted

## Context

The tracker needs to record job offers per application — compensation
ranges, equity/benefits notes, negotiation status, and a decision timestamp
(career-hub FE plan, backend follow-up Phase 4). Multiple offers per
application must be supported (counter-offers, competing offers).

## Decision

- `offers` table: `application_id` FK `ON DELETE CASCADE`, `currency`
  `VARCHAR(3)` (domain-normalized uppercase ISO code), `salary_min`/
  `salary_max` nullable `INTEGER` reusing the shared `_validate_salary`
  bounds (`MAX_SALARY_VALUE` = int4 max), `equity_notes`,
  `benefits_notes`, `notes` TEXT, `status` VARCHAR(20) default
  `received`, `decided_at` TIMESTAMPTZ, timestamps.
- `OfferStatus`: `received`, `negotiating`, `accepted`, `declined`,
  `expired`.
- **Single-accept invariant**: at most one `accepted` offer per
  application. The service checks `has_accepted(application_id, exclude=…)`
  on create and on patch-to-accepted and raises `OfferConflictError`
  (a `DuplicateJobError` subclass → 409). The check runs before the write;
  it is not DB-enforced (a partial unique index on
  `(application_id) WHERE status='accepted'` was considered but rejected —
  status is mutable text, and the service check covers the only write path).
- Salary coherence on PATCH is validated against the *merged* entity
  (existing + patch) before writing, so `salaryMin > salaryMax` can't be
  introduced piecemeal.
- API:
  - `GET|POST /api/applications/{id}/offers` (paginated, newest first)
  - `GET /api/offers?status=` — cross-application comparison view
  - `GET|PATCH|DELETE /api/offers/{id}`
- Nullable fields clear via explicit JSON null/blank → `clear_*` flags,
  same convention as contacts/interviews.
- `decided_at` is client-supplied and must be timezone-aware; no wall-clock
  stamping in the domain.
- Schema folds into pending migration `0004` per ADR 0014.

## Consequences

- Deleting an application cascades its offers.
- No application events emitted for offer changes (consistent with
  contacts/interviews).
- Query budget: `GET /api/applications/{id}/offers` ≤ 3 statements
  (application check + count + page).

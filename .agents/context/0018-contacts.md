# ADR 0018 — Contacts and application links

## Status

Accepted (2026-…)

## Context

The job tracker needs recruiter/interviewer tracking per application
(career-hub FE plan, backend follow-up Phase 3). Contacts are reusable
across applications (the same recruiter can appear in several pipelines),
so a global directory plus a join table is the natural model — the same
pattern Greenhouse/Lever use for candidate-side contacts.

## Decision

- `contacts` table: global directory (`name` required; `role`, `email`,
  `phone`, `linkedin_url`, `company`, `notes` optional). `company` is plain
  text — no companies entity exists yet.
- `application_contacts` join: composite PK `(application_id, contact_id)`,
  both FKs `ON DELETE CASCADE`, `is_primary` flag, `created_at`.
- **At most one primary contact per application**, enforced twice: a
  partial unique index `uq_application_contacts_primary` on
  `application_id WHERE is_primary` (database guarantee) and service-side
  demotion of the previous primary inside the same transaction.
- API:
  - `GET|POST /api/contacts`, `GET|PATCH|DELETE /api/contacts/{id}`
    (bounded pagination on list, ordered by name).
  - `GET|POST /api/applications/{id}/contacts[/{contact_id}]`,
    `DELETE /api/applications/{id}/contacts/{contact_id}`;
    `?primary=true` on attach promotes and demotes others.
  - Attaching an already-linked contact returns 409
    (`ContactAlreadyLinkedError`, a `DuplicateJobError` subclass so the
    shared conflict handler applies).
- Validation in `domain/contacts.py`: email regex, http(s)-only URL for
  `linkedin_url`, length caps. `ContactPatch` uses `clear_*` flags set by
  the route on explicit JSON null, mirroring `InterviewPatch`.
- Schema changes fold into the single pending migration `0004` per
  ADR 0014 (one unmerged revision at a time).

## Consequences

- Deleting a contact cascades its application links — history of *who* was
  attached is lost; acceptable for a personal tracker.
- No application events are emitted for link changes (consistent with
  interview scheduling decisions).
- Query budget: `GET /api/applications/{id}/contacts` is a single join
  query; contact CRUD is one statement each plus the session commit.

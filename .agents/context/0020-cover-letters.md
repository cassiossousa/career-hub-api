# ADR 0020 — Cover letters

## Status

Accepted

## Context

Applications need an optional per-application cover letter (career-hub FE
plan, backend follow-up Phase 5). The FE plans a plain-text editor;
structured JSON and PDF/print output are client-side concerns.

## Decision

- `cover_letters` table: `application_id` UNIQUE FK `ON DELETE CASCADE`,
  `locale` TEXT (validated via shared `clean_locale`/`LocaleSchema`),
  `subject` TEXT NULL, `body_text` TEXT NOT NULL (≤ 50k chars), timestamps.
- One letter per application — `UNIQUE(application_id)`; PUT is a true
  upsert via `INSERT … ON CONFLICT (application_id) DO UPDATE`
  (PostgreSQL dialect in the repository only).
- API: `GET|PUT|DELETE /api/applications/{id}/cover-letter`.
  - GET → 404 when absent; PUT creates or replaces (200 both ways);
    DELETE → 204, 404 when absent.
- **No lock-on-submit**: unlike resumes, letters stay editable for the
  application's whole life (deliberate — letters are often revised after
  submission).
- No application events emitted (consistent with contacts/offers).
- Schema folds into pending migration `0004` per ADR 0014.

## Consequences

- Deleting an application cascades its cover letter.
- Query budget: GET/PUT ≤ 2 statements (application check + letter op).

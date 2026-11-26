# ADR 0027 — Profile facts store

## Status

Accepted (2026-12-11)

## Context

Employer application forms ask the same questions every time: work
authorization, visa sponsorship, salary expectations, notice period,
relocation, portfolio/GitHub/LinkedIn links, and occasional demographic
questions. The job tracker already stores per-application resumes and
cover letters, but has no canonical place for these recurring answers —
the "application facts" gap identified in the auto-apply megaplan
(Phase 1). Auto-apply form fillers (Phase 2+) and the review UI both need
a single source of truth to resolve form fields deterministically before
any LLM fallback.

## Decision

- `profile_facts` table: `key` (unique slug, `^[a-z][a-z0-9_]*$`, ≤64 chars),
  `category` (one of eight `FactCategory` groups mirroring common form
  sections), `value` (required text ≤2000 chars), `sensitivity`
  (`normal|pii`), timestamps. PII flag exists so future auto-apply
  pipelines can gate sensitive answers behind explicit review.
- API is **key-addressed upsert**, not id-addressed CRUD:
  - `GET /api/facts?category=&limit=&offset=` — bounded list ordered by key.
  - `GET /api/facts/{key}` — single fact.
  - `PUT /api/facts/{key}` — upsert `{category, value, sensitivity?}`;
    replaces all mutable fields, returns 200 with the stored fact.
  - `DELETE /api/facts/{key}` — 204, 404 when absent.
- Keys are normalized (trim + lowercase) at the domain boundary, so
  `Work_Authorization` and `work_authorization` address the same row —
  important because form fillers will look up canonical snake_case keys.
- Domain module `domain/profile_facts.py` holds `FactCategory`,
  `FactSensitivity`, `ProfileFact`, `ProfileFactDraft`, and the
  `ProfileFactRepository` protocol; services/api stay thin per the
  layered architecture.
- No application events are emitted for fact changes — facts are
  user-profile data, not pipeline history.

## Consequences

- Fact keys are user-defined slugs; there is no closed catalog. The
  frontend owns suggested keys/labels (i18n), keeping the backend
  generic and the contract stable.
- `sensitivity=pii` is metadata only for now — nothing enforces it yet.
  Phase 2+ apply pipelines must treat PII facts as review-required.
- Resume/cover-letter PDF export stays frontend-owned: `ResumePdfViewer`
  already renders the print-styled document and the browser print dialog
  produces the PDF. No second renderer is added server-side; the apply
  worker will reuse the same print pipeline when it needs PDF bytes.
- Query budget: all fact endpoints are single-statement plus the session
  commit; list is bounded (`MAX_PAGE_SIZE`).

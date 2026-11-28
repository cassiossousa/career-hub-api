# ADR 0012: Single-locale resume/portfolio documents

Status: Accepted
Date: 2026-11-19
Supersedes: the per-field `LocalizedText` maps in ADRs 0010/0011

## Context

ADR 0010/0011 stored localized text as a `locale -> text` map on *every*
text field (`headline: {"en": ..., "pt-BR": ...}` inside `basics`,
`experience[].role`, `bullets[].text`, `projects[].summary`, and so on).
Authoring a document — by hand, by `scripts/import_portfolio.py`, or by an
external AI — required repeating the locale map on ~10 different field
shapes, and every consumer had to know which locales each field happened to
carry (they could differ per field).

The owner confirmed the product reality: a resume is generated from one
portfolio locale version and sent to one employer in one language — no
company requests multiple locale variants for a single application.

## Decision

- **Text fields are plain strings.** `LocalizedText` and `as_str_map` are
  deleted; every formerly-localized field is a bounded `str` cleaned by
  `clean_text` (`TEXT_MAX_LENGTH`).
- **Locale is one external, defining field.** A resume document is
  `{locale, summary, basics, ...}` — `locale` is a required top-level field
  validated by `clean_locale` (`LOCALE_PATTERN`). The portfolio stores one
  `PortfolioContent` per locale: `portfolio.data` is
  `{"filters": ..., "documents": {"en": {...}, "pt-BR": {...}}}`.
- **PUT /api/portfolio merges by locale.** The body is
  `{locale, ...content fields..., filters?}`; it replaces only that
  locale's document inside the singleton JSONB. `filters` is hoisted out
  of the per-locale document (it is locale-independent matching config,
  not content) and is entity-level: present → replaced, absent →
  preserved. The repository does the merge under `SELECT ... FOR UPDATE`
  so concurrent PUTs of different locales cannot lost-update.
- **Reads return the stored document verbatim.** GET /api/portfolio
  returns `{id, filters, documents: {locale: doc}}`; resume GETs return
  the single-locale document including its `locale`. No `?locale=` query
  param yet — it can be added later as a pure read-side selector.
- **Data migration `0002_resumes_localized_docs`** rewrites
  existing portfolio JSONB: it expands the union of per-field locale sets
  into per-locale documents (fields missing a locale fall back to that
  field's primary translation). No resume rewrite is needed — the
  `resumes` table is created empty in the same revision, so old-format
  resume rows cannot exist.

## Rationale

- **One locale per write** matches how documents are actually authored:
  a pt-BR resume is written in Portuguese, not as `{en, pt-BR}` pairs on
  every field. It also halves payload size and removes an entire class of
  "which locales does this field have?" bugs.
- **Portfolio keeps multi-locale, resumes stay single-locale** because
  the portfolio is the canonical profile reused across applications
  (locale versions dictate generated resumes), while a resume is bound
  1:1 to one application and one submitted document — "what did I send?"
  has exactly one answer.
- **Filters hoisted, not duplicated**: storing them per-locale would
  force `preset=profile` (ADR 0010) to pick an arbitrary locale's rules.
  They are matching configuration, not localized content.
- **JSONB shape change, no DDL**: same trade-off as ADR 0010 — the
  document shape is owned by the domain and versioned with the contract;
  the migration rewrites `data` in place.

## Consequences

- `Portfolio.filters` is entity-level; `PortfolioContent` no longer
  carries it. `PUT /api/portfolio` without `filters` preserves stored
  rules (documented on the schema).
- `ResumeContent.locale` is required; `POST /api/resumes` and all resume
  PUT bodies must include it (422 otherwise).
- Downgrade of `0003` is best-effort: portfolio keeps the
  alphabetically-first locale document; resumes wrap fields back into
  single-entry maps. Restore from backup for a faithful rollback.
- Future work: `?locale=` selector on GETs once a client needs it; a
  `defaultLocale` marker if "which locale is canonical" ever matters.

## Amendment (2026-11-24): relaxed `basics` optionality

`PortfolioBasics.headline`, `subtitle`, and `location` are now optional
(`str | None`, blank cleans to `None`). Only `full_name` remains required —
the portfolio document still must carry a `basics` object, but
marketing/presentation fields no longer block a minimal profile.
`avatar_url`/`links` were already optional. Resume documents share
`PortfolioBasics`, so the same relaxation applies there. Match scoring
already tolerates absent text (empty section is skipped). `username` was
removed entirely — identity links live in `basics.links` instead.

## Amendment (2026-11-25): `avatar_url` removed

`PortfolioBasics.avatar_url` (and `AVATAR_URL_MAX_LENGTH`) is removed from
the domain, API schemas, and OpenAPI contract — presentation imagery is
not part of the stored document. Stored JSONB documents that still carry
an `avatar_url` key are tolerated on read (`from_dict` ignores unknown
keys); clients must stop sending it (`extra="forbid"` rejects it with
422). Resume documents share `PortfolioBasics`, so the field is gone
there too.

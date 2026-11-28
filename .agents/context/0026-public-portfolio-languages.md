# ADR 0026 — Public portfolio languages endpoint

## Status

Accepted

## Context

The public professional-portfolio site (a separate Vite SPA) needs to render
the owner's spoken languages — a small canonical set with proficiency and
per-locale display names. The existing `GET /api/portfolio` requires the
Bearer `API_KEY`, which cannot be embedded in a public bundle (ADR 0007
already flags browser-embedded keys as interim anti-abuse only). Routing the
read through a proxy or a second scoped key adds machinery for data that is
public by nature: portfolio content is meant to be displayed on the open web.

## Decision

- Portfolio documents gain an optional `languages` list per locale:
  `{language, proficiency, labels}` where `language` is a closed enum
  (`LanguageName`) and `proficiency` is free text bounded to 100 chars
  (canonical CEFR/native values are recognized for display humanization,
  anything else renders verbatim). `labels` maps locale -> `{name?,
  proficiency?}` display overrides, mirroring the technical-skill `labels`
  mechanism (ADR 0021 amendment). Stored inside the existing portfolio
  JSONB — no schema migration.
- New unauthenticated read endpoint `GET /api/portfolio/languages?locale=`:
  returns the union of languages across all stored documents (deduplicated by
  canonical language+proficiency), each display-resolved for the requested
  locale via `labels[locale] -> labels["en"] -> humanized value`. `locale`
  defaults to `en` and is pattern-validated (422 on garbage). No portfolio
  row yet -> `200 {"languages": []}`, never 404, so the site can fall back
  silently.
- `PUT /api/portfolio` remains the only write path and stays Bearer-protected;
  `languages` round-trips through the existing per-locale document upsert.
- The endpoint lives on a separate `APIRouter` without `require_api_key` in
  `api/routes/portfolio.py`; it exposes ONLY resolved display strings plus the
  canonical enums — no filters, timestamps, or internal ids.

## Consequences

- The public site needs `CORS_ALLOWED_ORIGINS` to include its origin; the
  endpoint is read-only and reveals nothing beyond what the portfolio
  already publishes.
- Language names are a closed enum while proficiency is free text: adding a
  language is an API change (enum + contract); adding a proficiency level is
  not — it is just document content, matching the resume `LanguageEntry`
  contract.
- If more portfolio sections go public later, they get their own scoped
  public endpoints rather than opening `/api/portfolio` itself.

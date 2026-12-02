# ADR 0040 — Public portfolio site document endpoint

## Status

Accepted

## Context

The public professional-portfolio SPA is moving off its MDX content
pipeline to consume portfolio content from this API. `GET /api/portfolio`
requires the Bearer `API_KEY`, which cannot live in a public bundle (ADR
0007 caveat; ADR 0026 already established the public-read precedent for
`/api/portfolio/languages`). The site needs the full per-locale document —
basics, summary, experience with bullet skill tags, skill groups, and
languages — not just languages.

## Decision

- New unauthenticated `GET /api/portfolio/site` on the portfolio
  `public_router` returns `{documents: {<locale>: PortfolioSiteDocument}}`.
- `PortfolioSiteDocument` mirrors `PortfolioContent` field names in
  camelCase (the `ApiModel` wire convention) with two deliberate deltas:
  - `projects` is **excluded** — GitHub is the project source of truth
    (ADR 0041); the stored `PortfolioContent.projects` remains for
    job-tracker matching but is not served publicly.
  - `languages` is display-resolved per document locale (`{language,
    proficiency, name, proficiencyLabel}`), reusing the ADR 0026 resolution
    chain (`labels[locale] -> labels["en"] -> humanized`).
- No `filters`, `id`, or timestamps are exposed.
- 404 (standard envelope) when no portfolio exists; the SPA treats any
  non-2xx as "use bundled snapshot".
- Writes are unchanged: `PUT /api/portfolio` stays Bearer-protected.

## Consequences

- The public site needs `CORS_ALLOWED_ORIGINS` to include its origin.
- The endpoint reveals exactly what the public portfolio publishes —
  nothing more. If a field must stay private it simply isn't added here.
- Per ADR 0026's closing note, further public portfolio sections get their
  own scoped endpoints rather than opening `/api/portfolio`.

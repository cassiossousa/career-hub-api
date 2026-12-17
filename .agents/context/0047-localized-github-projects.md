# ADR 0047 — Localized GitHub projects inside the portfolio site payload

## Status

Accepted

## Context

ADR 0040 excluded `projects` from `GET /api/portfolio/site` and ADR 0041
served a single locale-agnostic feed via `GET /api/github/projects`, forcing
the SPA to merge two fetches client-side. Two problems followed:

- The SPA re-filtered the feed (`topics.includes('resume') || featured`),
  and README frontmatter `topics:` could silently erase the curation marker
  — featured repos vanished from the page.
- Project editorial content had no locale dimension: pt-BR visitors saw
  English titles, summaries, and highlights even though every featured repo
  now ships a translated `README.pt-BR.md`.

## Decision

- `GET /api/portfolio/site` gains a top-level `projects` map keyed by
  locale (`{documents, projects: {<locale>: [GithubProject]}}`). Locales are
  the document locales plus the base locale `en`. Documents remain the
  critical payload: a missing service, missing `GITHUB_USERNAME`, or an
  upstream failure yields an empty/partial `projects` map instead of
  failing the read.
- `GithubProjectsService.list_projects(locale)` resolves editorial fields
  (`title`, `description`, `summary`, `highlights`) from
  `README.<locale>.md` siblings of the default README, merged per-field over
  the base parse; repo facts (`slug`, `repo_url`, `demo_url`, `stars`,
  `technologies`, `topics`, `category`, `featured`) stay locale-neutral and
  always come from the base README/repo. The base locale fetches no
  variant.
- `GithubProjectsSource` gains `get_readme_variant(owner, repo, filename)`;
  `infrastructure/github.py` implements it via the contents API with the
  raw Accept header (404 → None).
- The TTL cache is keyed per locale; stale-on-failure applies per locale.
- `GET /api/github/projects` stays, gaining a validated `?locale=` query
  param (default `en`, `LocaleSchema`-bounded so the filename cannot
  traverse paths).
- `normalize_repo`'s `featured` fallback now uses `repo.is_featured` (repo
  topics) instead of the frontmatter-overridable `topics`, fixing the
  silent-drop bug; the SPA stops re-filtering and renders the feed.
- `parse_readme`'s description extraction skips `#` headings and README
  locale-switcher lines (`[English](README.md) | ...`) — the switcher
  line previously became the project description on every repo that
  gained a translated README.

## Consequences

- The SPA makes one fetch (`/api/portfolio/site`) for documents + projects;
  `/api/github/projects` remains for compatibility and direct consumers.
- Adding a locale is automatic: a new document locale triggers
  `README.<locale>.md` lookups; repos without the file fall back per-field.
- README fan-out doubles for non-base locales (bounded by
  `MAX_PROJECTS_FETCHED`); the per-locale TTL cache absorbs repeats.
- Amends ADR 0040 (site payload now includes projects) and ADR 0041
  (feed is per-locale; `featured` semantics fixed).

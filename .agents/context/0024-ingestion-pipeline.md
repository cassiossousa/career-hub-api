# ADR 0024: Job Ingestion Pipeline

## Status

Accepted — 2026-11.

## Context

The Radar needs a way to populate `jobs` from external boards without
manual entry. Requirements: deterministic parsing, dedup on re-scrape,
per-source auditability, politeness (timeouts, robots.txt, honest UA),
and two trigger paths — an API endpoint for on-demand runs and a
worker/cron for scheduled runs — over **one** shared service.

Prior art: every serious ATS/aggregator (Greenhouse, Lever, Indeed,
LinkedIn, RSS readers) records fetch provenance per record and treats
scraping as a batch job with run auditing; RSS/Atom consumers
(Google News, Feedly) dedupe on GUID/link; job boards expose either
JSON APIs (RemoteOK) or RSS feeds (WeWorkRemotely).

## Decision

- **`ingestion_runs` table** (migration `0005_ingestion_pipeline`):
  append-only audit of every run — source, status
  (`succeeded`/`partial`/`failed`), fetched/inserted/updated/failed
  counts, bounded error text, start/finish timestamps.
- **`IngestionService`** (`services/ingestion.py`) is the single
  orchestration point: fetch → validate → evaluate `filter_result`
  against stored `PortfolioFilters` → `JobRepository.upsert_seen` →
  record run. Both `POST /api/ingestion/*` and
  `python -m job_tracker_api.ingestion_worker` call it; neither
  duplicates logic.
- **Fetchers live in `infrastructure/ingestion/`** behind the domain
  `JobFetcher` protocol. `PoliteHttpClient` wraps httpx with a
  descriptive UA, 15s timeout, redirect following, per-host robots.txt
  caching (fetched via httpx + `robotparser.parse`, never
  `robotparser.read` which has no timeout), and `FetchError` on
  network/HTTP/robots failures.
- **Parsers are pure functions** (`parsers*.py`): RemoteOK JSON API,
  WeWorkRemotely RSS (programming category), and the Remotive public
  job-board API (amended 2026-12) are implemented for real, surfaced
  under `JobSource.REMOTE` via `RemoteBoardsFetcher`. Additionally implemented: Sólides
  via its official public MCP server (`mcp.solides.com.br`, JSON-RPC
  over streamable HTTP — `infrastructure/ingestion/mcp.py`, no auth),
  Empregos.com.br via its public elasticsearch-backed search API
  (`gatewayb2c.empregos.com.br`), Cate SP — the Prefeitura de São
  Paulo board backing `JobSource.CASA_DO_TRABALHADOR` — via its
  WordPress `admin-ajax.php` listing endpoint, and Gupy via the public
  `portal.gupy.io/api/job-search/jobs` aggregate feed (newest-first,
  page-capped — amended 2026-11). Google Jobs is config-gated on
  SerpApi (`INGESTION_GOOGLE_JOBS_API_KEY` + `INGESTION_GOOGLE_JOBS_QUERY`;
  the key is scrubbed from `FetchError` text before it can reach run
  audit rows). SINE Bahia and `other` still return
  `IngestionUnsupportedError` — runs are recorded `failed` with the
  reason rather than fabricating data. `manual` maps to `EmptyFetcher`
  (nothing to scrape).
- **Politeness**: `PoliteHttpClient` enforces a per-host minimum
  interval (`_throttle`) in addition to timeout/UA/robots.txt, since
  HTML scrapers issue many sequential requests per run. HTTP 429
  responses retry up to 3 times with capped exponential backoff,
  honoring `Retry-After` when present (added 2026-11 after the
  Empregos.com.br gateway rate-limited whole runs on page 1).
- **Closure detection**: postings disappear when they close, so
  `JobFetcher.full_enumeration` declares whether `fetch()` returns the
  source's complete current listing (RemoteOK+WWR+Remotive aggregate — strict,
  any feed failure fails the run; Cate — all listing pages). After a
  successful full-enumeration run, `JobRepository.close_unseen` stamps
  `jobs.closed_at` on previously-seen jobs that were neither refreshed
  nor matched by any fetched item's `url`/`(source, external_id)` —
  the exclusion list keeps postings that failed validation from being
  wrongly closed. Page-capped fetchers (Sólides, Empregos.com.br)
  declare `False`: absence inside a bounded window proves nothing.
  `upsert_seen` clears `closed_at` when a posting reappears. Manual
  jobs (`last_seen_at IS NULL`) are never auto-closed. `closedAt` is
  exposed on `JobResponse` (migration `0007_job_closed_at`).
- **Dedup/upsert**: `JobRepository.upsert_seen(draft, seen_at=...)`
  matches on `url` or `(source, external_id)`, overwrites
  scraper-owned fields deterministically, and stamps `last_seen_at`.
  Match scores remain runtime-only (ADR 0015) and are untouched.
- **`filter_result` stamping**: new pure `domain/job_filters.py::
  evaluate_filter_result` maps level/area/location/remote against
  `PortfolioFilters` to an explicit `JobFilterResult`
  (`passed`/`filtered_*`), first failing rule wins. `UNKNOWN` level
  fails closed: it is filtered whenever the level whitelist excludes
  it (amended 2026-11 — previously it never filtered on level, which
  let undetermined-seniority postings, including non-tech roles,
  pass as `passed`). `POST /api/ingestion/reevaluate` recomputes
  stored jobs (bounded at 10k).
- **Area classification**: scrapers never emit `area`, so every
  ingested job collapsed to `JobArea.OTHER` and failed any area
  whitelist (amended 2026-11). `IngestionService._to_draft` now falls
  back to `domain/job_classification.py::classify_area`, a pure
  keyword classifier over the folded title (broad rules, generic
  "developer" → `FULLSTACK`) then the description (narrow distinctive
  needles only — generic terms like "api"/"sql" would misclassify
  almost every body). Parser-supplied `area` always wins; no match
  stays `OTHER`. `upsert_seen` overwrites `area` on refresh, so the
  next run reclassifies stored rows without a migration.
- **Deployment**: `docker-compose.yml` gains an opt-in `worker`
  service (compose profile `ingestion`, 6h default interval).
  Production scheduling moved off Render cron to a GitHub Actions
  schedule (`.github/workflows/ingestion.yml`, every 6h) that calls
  `POST /api/ingestion/runs` on the deployed API — no `DATABASE_URL`
  secret in CI and no Render cron billing. The worker owns its
  transaction boundary
  (`session.commit()`), exempted in `.semgrep.yml` alongside
  `api/dependencies.py`.
- **`INGESTION_LIVE_FETCH`** (default `true`): when `false`,
  `build_fetchers` swaps every network-backed fetcher for an
  `UnsupportedFetcher`, so runs record honest `failed` rows without
  third-party I/O. `scripts/fuzz_api.py` sets it for its ephemeral
  server — `POST /api/ingestion/runs` executes fetchers synchronously,
  and live scraping can exceed the Schemathesis request timeout
  (added 2026-11 after the `api-fuzz` CI job began failing on
  `Read timed out` for `POST /api/ingestion/runs`).
- **Dependency**: `beautifulsoup4` for HTML→text extraction
  (user-approved "industry standard" choice); `soupsieve` arrives as
  its transitive dep. No other new dependencies.

## Consequences

- New endpoints: `POST /api/ingestion/runs` (one source or all),
  `GET /api/ingestion/runs[/{id}]`, `POST /api/ingestion/reevaluate`.
- Unsupported sources produce honest `failed` run rows — dashboards
  can distinguish "source down" from "no jobs found".
- `run_all` skips `manual`/`other` (not feeds); per-source endpoint
  still accepts them (`manual` succeeds empty, `other` fails).
- Adding a real scraper later = one fetcher + parser + tests; the
  service/audit/dedup path is unchanged. Declare
  `full_enumeration=True` only when the fetch truly lists everything —
  it opts the source into automatic closure detection.
- `closed_at` is system-managed only: not settable via `JobCreate`/
  `JobPatch`, cleared automatically on re-ingestion.

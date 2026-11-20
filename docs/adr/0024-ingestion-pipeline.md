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
- **Parsers are pure functions** (`parsers.py`): RemoteOK JSON API and
  WeWorkRemotely RSS (programming category) are the only deterministic
  public feeds implemented for real, surfaced under
  `JobSource.REMOTE`. Brazilian boards (Gupy, Sólides,
  Empregos.com.br, SINE Bahia, Casa do Trabalhador), config-gated
  Google Jobs, and `other` return `IngestionUnsupportedError` — runs
  are recorded `failed` with the reason rather than fabricating data.
  `manual` maps to `EmptyFetcher` (nothing to scrape).
- **Dedup/upsert**: `JobRepository.upsert_seen(draft, seen_at=...)`
  matches on `url` or `(source, external_id)`, overwrites
  scraper-owned fields deterministically, and stamps `last_seen_at`.
  Match scores remain runtime-only (ADR 0015) and are untouched.
- **`filter_result` stamping**: new pure `domain/job_filters.py::
  evaluate_filter_result` maps level/area/location/remote against
  `PortfolioFilters` to an explicit `JobFilterResult`
  (`passed`/`filtered_*`), first failing rule wins, `UNKNOWN` level
  never filters on level. `POST /api/ingestion/reevaluate` recomputes
  stored jobs (bounded at 10k).
- **Deployment**: `docker-compose.yml` gains an opt-in `worker`
  service (compose profile `ingestion`, 6h default interval);
  `render.yaml` gains a `cron` service running the same worker
  module every 6h. The worker owns its transaction boundary
  (`session.commit()`), exempted in `.semgrep.yml` alongside
  `api/dependencies.py`.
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
- Adding a real Brazilian scraper later = one fetcher + parser +
  tests; the service/audit/dedup path is unchanged.

# ADR 0036 — Board fetchers, bulk match ranking, and duplicate scan

## Status

Accepted (2026-12-12)

## Context

Jobfit's proven wins worth adopting: first-party ATS board ingestion
(Greenhouse/Lever public JSON APIs — the same endpoints big companies
publish themselves), bulk ranked matching against a candidate baseline,
and fuzzy cross-source "seen opening" dedup. All must fit the existing
`JobFetcher`/`IngestionService` pipeline, the runtime-only scoring rule
(ADR 0015), and the read-only posture (no auto-merge, no auto-close).

## Decision

- **Fetchers** (`infrastructure/ingestion_fetchers_boards.py` +
  `ingestion_parsers_boards.py`): `JobSource.GREENHOUSE` and
  `JobSource.LEVER` (Text columns — contract-only change). One GET per
  configured board/company against
  `boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true` and
  `api.lever.co/v0/postings/{company}?mode=json`; HTML content goes
  through the existing `html_to_text`. `external_id` is
  `{board}:{job_id}` so the same role on two boards never collides.
- **Config-gated**: `INGESTION_GREENHOUSE_BOARDS` /
  `INGESTION_LEVER_COMPANIES` (comma-separated). Empty config →
  `IngestionUnsupportedError`, so `run_all` records honest `failed`
  runs instead of scraping unbounded boards. Board tokens/slugs are
  validated (`^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$`) before URL
  interpolation.
- **`full_enumeration=False`** for both fetchers: a config edit must
  never mass-close jobs whose boards were removed; revisit closure
  detection after observing stability.
- **Bulk ranking**: `MatchService.rank_jobs` resolves the baseline once
  (application resume → portfolio best locale, same rule as
  `match_job`) and batch-scores via `JobRepository.get_many`.
  `POST /api/match/rank` accepts `{algorithm, applicationId?, locale?,
  jobIds}` with `jobIds` bounded to `MAX_RANK_JOB_IDS = 200`; results
  are score-desc/job-id-asc and still never persisted.
- **Duplicate scan**: `domain/job_dedup.py` mirrors jobfit's
  `SeenStore` semantics — company names compared after stripping legal
  suffixes; role titles as word multisets with synonym folding
  (developer/dev→engineer, sr→senior, jr→junior), gender-marker removal
  (m/f/d/w/x), and difflib typo tolerance on words ≥4 chars (a genuinely
  different word still means a different job). `GET
  /api/jobs/duplicates?limit=` (≤500) returns advisory groups over the
  newest N jobs — deterministic union-find, read-only, never merges or
  closes rows.

## Consequences

- Ingestion coverage grows only where explicitly configured; unsupported
  and unconfigured sources keep their honest-failure contract.
- Ranking cost is bounded (≤200 ids, one baseline resolution, one
  `get_many`) and stays runtime-only per ADR 0015.
- Duplicate groups are advisory — the human reviews; exact dedup at
  upsert (`url` / `(source, external_id)`) is unchanged.
- Optional phase C (LLM/web discovery) remains deferred behind a
  disabled-by-default flag.

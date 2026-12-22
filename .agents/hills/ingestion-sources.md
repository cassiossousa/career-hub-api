---
hill: ingestion-sources
area: src/job_tracker_api/infrastructure/ingestion_*, domain/job_types.py, infrastructure/config.py
last-measured: 2dfedd3 — 2026-12-21
---

# Ingestion source scouting & coverage

## Baseline

9 live fetcher sources registered in `build_fetchers`
(`ingestion_fetchers.py`): `REMOTE` (RemoteOK + WeWorkRemotely +
Remotive aggregator), `SOLIDES`, `EMPREGOS_COM_BR`,
`CASA_DO_TRABALHADOR` (Cate SP), `GUPY`, `GREENHOUSE` + `LEVER` +
`ASHBY` (config-gated board lists), and `GOOGLE_JOBS` (SerpApi,
key-gated). Since the source-diet change the five zero-config sources
(`REMOTE`, `SOLIDES`, `EMPREGOS_COM_BR`, `CASA_DO_TRABALHADOR`, `GUPY`)
are opt-in via `INGESTION_SOURCES` (default `solides`) — new-source
work should weigh whether the source belongs behind that gate or a
config-gated path. `SINE_BAHIA` is the known **buggy/auth-gated** source —
`UnsupportedFetcher` records an honest failed run
("candidate-login-gated portal; no public feed"). `MANUAL` is
intentionally empty; `OTHER` is not ingestible.

## Fitness

Not a single number — a research + bounded-implementation loop:

1. **Scout** — map candidate locations (public APIs, official feeds,
   ATS board lists, government/open-data portals, niche tech boards,
   GitHub repos aggregating tech roles) and score each by expected
   value to THIS user: volume of postings matching the portfolio's
   stack and past-role areas/levels/remote prefs, divided by effort and
   access risk. Record the scored map in this file's "Candidate map"
   section — it persists across loops so candidates aren't re-researched.
2. **Improve** — land at most ONE bounded change, in strict priority
   order:
   a. **Unblock a buggy parser** — make an auth-gated/unsupported source
      work via a legitimate public surface (official API, open-data
      feed, public search endpoint, documented partner channel). This is
      the TOP priority every loop.
   b. **New source** — add a `JobSource` + fetcher/parser pair for the
      best-scoring unclaimed candidate.
   c. **Targeting** — sharpen an existing fetcher (query lists, board
      tokens, region filters, `INGESTION_*` config) toward higher
      portfolio/past-role match yield.
3. **Verify** — the source's unit/contract tests plus an honest-run
   check: a live `POST /api/ingestion/runs` (or worker invocation)
   against the real endpoint must produce real postings or an honest
   `failed` run — never fabricated rows, never silent empty success
   when the upstream is broken.

## Target

Every loop either (a) converts a buggy/unsupported source into a
working one, or (b) adds/tightens a source that demonstrably raises
the count of relevant postings reaching `GET /api/jobs` (match scores,
`preset=profile` hit rate, dedup-clean yield). Value is measured
against the user's actual profile — check the portfolio documents and
application history before scoring, not generic job-board popularity.

## Integrity rules

- **No credential circumvention.** "Unblocking" a buggy parser means
  finding the public/official surface — never scraping behind a login
  with borrowed/guessed credentials, session tokens, or CAPTCHA
  bypass. If the only path is auth-gated with no public equivalent,
  keep the honest `UnsupportedFetcher` and record the finding.
- **No blacklist bait.** Respect `robots.txt`, rate limits, and the
  `PoliteHttpClient` conventions; bounded pagination only; no
  unbounded crawling. A source that gets us IP-blocked is a failed
  loop, not a win.
- **Honest runs stay honest.** Unsupported sources keep returning
  `IngestionUnsupportedError`; `full_enumeration` is only claimed when
  the fetch truly enumerates (see `RemoteBoardsFetcher` strictness).
- New `JobSource` enum values, `INGESTION_*` settings, and fetcher
  modules follow the existing layering (fetchers/parsers in
  `infrastructure/`, pure parsing where possible). New dependencies
  need explicit approval. DDL only via Alembic if a source needs new
  columns — prefer none.
- Dedup stays via `JobRepository.upsert_seen` — never bypass it.
- Candidate-map entries carry: source/location, public surface URL,
  auth requirement, expected relevance (portfolio/past-role match
  rationale), effort estimate, risk (ToS/rate-limit/blocking), status.

## Environment

Local for implementation + unit tests; Docker stack (already-up
compose) for live ingestion-run verification; some candidates need
API keys (`INGESTION_*` secrets — user provides, never committed).

## Candidate map

| Location | Public surface | Auth? | Relevance rationale | Effort | Risk | Status |
| -------- | -------------- | ----- | ------------------- | ------ | ---- | ------ |
| Ashby ATS boards | `api.ashbyhq.com/posting-api/job-board/{org}` — full list, one GET, inline descriptions | none | Major ATS for remote-first tech cos; org list is config-curated | low | low | **landed 2026-12-21** (`JobSource.ASHBY`, `INGESTION_ASHBY_ORGS`) |
| SmartRecruiters ATS boards | `api.smartrecruiters.com/v1/companies/{co}/postings` — `totalFound` + offset paging | none | Large global ATS, many BR-remote roles | medium (pagination per company) | low | candidate — next loop if yield justifies |
| Arbeitnow | `arbeitnow.com/api/job-board-api` — free JSON, 300/page by `created_at` | none | EU-heavy board, some remote | medium | low | rejected for `REMOTE` (paginated ≠ enumeration); viable only as own non-enumerating source |
| Jobicy | `jobicy.com/api/v2/remote-jobs` — cursor pagination, `hasMore` unbounded | none | Remote-only board, good stack match | medium | low | rejected — no provable complete listing |
| Working Nomads | `workingnomads.com/api/remote-jobs` — returns ~38 "exposed" jobs only | none | Remote-only aggregator | low | low | rejected — partial feed, would break `full_enumeration` honesty |
| Himalayas | `himalayas.app/jobs/api` — cursor pagination (`nextCursor`) | none | Remote tech board | medium | low | rejected — paginated, same enumeration problem |
| SINE Bahia | candidate-login portal | login | BR public-sector jobs | — | — | blocked — no public surface; stays `UnsupportedFetcher` |

## Loop log

| Date | HEAD | Metric before→after | Change | Outcome |
| ---- | ---- | ------------------- | ------ | ------- |
| 2026-12-02 | 931090d+ | live sources 8 → 9 | added Remotive public job-board API: `ingestion_parsers_remotive.py` parser aggregated into `RemoteBoardsFetcher` (RemoteOK + WWR + Remotive); `test_ingestion_parsers_remotive.py` + fetcher test updates; SINE_BAHIA stays honest `UnsupportedFetcher` | improved |
| 2026-12-21 | 2dfedd3 | live sources 8 → 9 (+1 ATS) | populated candidate map (Ashby/SmartRecruiters/Arbeitnow/Jobicy/WorkingNomads/Himalayas probed live); landed `JobSource.ASHBY` + `AshbyBoardsFetcher`/`parse_ashby_board` + `INGESTION_ASHBY_ORGS` config — verified against live `api.ashbyhq.com` (one GET, full list, inline `descriptionPlain`); remote semantics: `workplaceType=="remote"` wins, bare `isRemote` counts only without workplaceType (Ashby sets it on hybrid roles) | improved |

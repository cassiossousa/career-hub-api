# Runbook — Job-hunt pipeline (ingestion → ranking → tailoring → apply)

Operational guide for the jobfit-inspired pipeline: board ingestion,
bulk match ranking, resume tailoring drafts, and the human-gated apply
flow. See ADRs 0015, 0024, 0032, 0035, 0036.

## 1. Configure ingestion sources

Zero-config sources are **opt-in** via `INGESTION_SOURCES` (default:
`solides` only). RemoteOK/WeWorkRemotely/Remotive (`remote`),
Empregos.com.br, Cate SP (`casa_do_trabalhador`), and the **Gupy public
portal** (`gupy`, ~80k postings) ingest nothing until listed:

```bash
INGESTION_SOURCES=solides,gupy,remote
```

- Comma-separated `JobSource` values; whitespace is trimmed. Empty
  disables every zero-config source. Unlisted sources get no fetcher —
  `run_all` skips them silently (no failed-run noise), and an explicit
  `POST /api/ingestion/runs {"source": "gupy"}` records an honest
  `"no fetcher registered"` failure.
- Config-gated sources are NOT listed in `INGESTION_SOURCES` — they
  activate via their own settings and stay honest (empty config records
  a `failed` run, visible in `GET /api/ingestion/runs`):

```bash
# Greenhouse board tokens — the {board} slug in boards.greenhouse.io/{board}
INGESTION_GREENHOUSE_BOARDS=acme-corp,globex

# Lever company slugs — the {company} in jobs.lever.co/{company}
INGESTION_LEVER_COMPANIES=initech,umbrella

# Ashby org slugs — the {org} in jobs.ashbyhq.com/{org}
INGESTION_ASHBY_ORGS=acme-corp

# Google Jobs via SerpApi (paid) — api key + query both required
INGESTION_GOOGLE_JOBS_API_KEY=...
INGESTION_GOOGLE_JOBS_QUERY=desenvolvedor frontend
INGESTION_GOOGLE_JOBS_LOCATION="São Paulo, Brazil"   # optional
INGESTION_GOOGLE_JOBS_GL=br                          # optional, default br
```

- Comma-separated; whitespace around entries is trimmed.
- Empty = the fetcher records an honest `failed` ingestion run
  (`"no boards configured"` / `"requires INGESTION_GOOGLE_JOBS_*"`) —
  visible in `GET /api/ingestion/runs`, not silent.
- Board fetchers and Google Jobs set `full_enumeration=False`: removing
  a board from the list never mass-closes its jobs. Exact dedup still
  applies on `url` / `(source, external_id)` where `external_id` is
  `{board}:{job_id}` (boards), `gupy:{id}` (Gupy portal), or
  `google:{job_id}` (SerpApi).
- `INGESTION_LIVE_FETCH=false` disables ALL live fetchers (used by
  `scripts/fuzz_api.py`).
- Job expiry has two triggers, both stamping `closed_at` (reopened
  automatically if the posting reappears):
  - **Complete enumeration** (`full_enumeration=True` — `remote`,
    `casa_do_trabalhador`): a previously-seen job missing from the
    listing is closed at the end of that run.
  - **Staleness** (`INGESTION_STALE_DAYS`, default 30, `<= 0` disables):
    after any successful source run, that source's jobs whose
    `last_seen_at` is older than the window are closed — the safety net
    for partial feeds (Gupy, Empregos, Solides, Google Jobs, boards)
    where absence from one page window proves nothing. A failed fetch
    never expires anything, and manual jobs (`last_seen_at` NULL) are
    never auto-closed.
- SINE Bahia remains unsupported: the portal is candidate-login-gated
  with no public feed.

Trigger a run: `POST /api/ingestion/runs` (all sources) or the
`ingestion` compose profile / `ingestion.yml` schedule for
`python -m job_tracker_api.ingestion_worker`.

## 2. Rank jobs by match

`POST /api/match/rank` bulk-scores up to 200 job ids against one
baseline — the application's resume when `applicationId` is given and a
resume exists, else the portfolio's best locale. Same deterministic
scoring as `GET /api/jobs/{id}/match` (ADR 0015); results are
score-desc, job-id-asc, never persisted.

```bash
curl -X POST "$API_URL/api/match/rank" \
  -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" \
  -d '{"jobIds": [12, 34, 56], "algorithm": "hybrid", "applicationId": 7}'
```

Typical flow: `GET /api/jobs?...` → take page ids (≤200) → rank → sort
the UI list by returned score.

## 3. Find duplicate postings

`GET /api/jobs/duplicates?limit=200` returns advisory groups of
likely-duplicate openings across sources (company suffix-insensitive,
role word-multiset with typo/synonym tolerance — ADR 0036). Read-only:
nothing is merged or closed; use it to spot the same role on Greenhouse
+ Lever + a board scraper before applying twice.

## 4. Tailor a resume for an application

Two endpoints, both Bearer-auth:

- `GET /api/applications/{id}/tailoring` — deterministic suggestions
  (missing terms, unmet requirements, guidance codes). Always available,
  never calls an LLM.
- `POST /api/applications/{id}/resume/tailor` — **dry-run LLM draft**.
  Requirements: application `saved`, resume already saved (seed from
  portfolio first via the UI), and LLM tailoring enabled (below).
  Returns `{document, suggestions, guard, meta, llmEnabled}` —
  **nothing is persisted**. Review the document, then save it with the
  existing `PUT /api/applications/{id}/resume` (409 `resume_locked`
  once submitted).

### LLM tailoring flags

```bash
LLM_BASE_URL=https://...        # OpenAI-compatible endpoint
LLM_API_KEY=...
LLM_MODEL=...
LLM_MONTHLY_TOKEN_budget=...    # shared killswitch (apply + tailoring)
LLM_RESUME_TAILORING_ENABLED=true   # separate opt-in — see warning
```

**PII warning**: the resume document (including contact details) is sent
to the configured endpoint. Keep `LLM_RESUME_TAILORING_ENABLED=false`
unless the endpoint is trusted; deterministic suggestions remain fully
local either way.

- Budget: `resume_tailoring` events count toward the same monthly token
  budget as apply-run drafting (`llm_tokens_since`). Exhausted → the
  tailor endpoint returns 422 and the event timeline shows
  `budget_exhausted`.
- Guard: every draft passes `validate_tailored_resume` — name, contact
  links, employers, dates, education, certifications, languages, and
  projects are frozen. Violations appear in `guard.violations` and the
  application event timeline (`resume_tailoring` events); they never
  auto-block or auto-apply — the human decides.
- Audit: events carry `model`, `prompt_sha256`, token counts, and
  outcome — never the raw prompt.

## 5. Resume document schema versions

Resume documents carry `schemaVersion` (currently `1`). Reads
self-migrate: `ResumeContent.from_dict` upgrades legacy payloads in
memory, and any `PUT` writes the current version. To stamp stored rows
explicitly:

```bash
python scripts/migrate_resume_schema.py --dry-run   # preview
python scripts/migrate_resume_schema.py             # apply
```

Requires `DATABASE_URL` only (no `API_KEY`). When the document shape
evolves: bump `RESUME_SCHEMA_VERSION`, add a step to
`domain/resume_schema._MIGRATIONS`, update the ADR, run the script.
Documents declaring a *newer* schema fail closed (422) rather than
misrender — deploy readers before writers produce them.

## 6. Apply flow (unchanged gates)

Apply runs stay human-gated end to end (ADR 0032): enqueue → inspect →
`ready_for_review` → human approve → **manual submit only**. Tailored
resumes feed the run through the normal resume document; nothing in this
pipeline auto-submits.

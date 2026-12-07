---
area: jobs-and-matching
paths: src/job_tracker_api/api/routes/jobs.py src/job_tracker_api/api/routes/matching.py src/job_tracker_api/api/routes/filter_presets.py src/job_tracker_api/api/routes/export.py src/job_tracker_api/domain/jobs.py src/job_tracker_api/domain/job_filters.py src/job_tracker_api/domain/matching*.py src/job_tracker_api/services/jobs.py src/job_tracker_api/services/matching.py src/job_tracker_api/services/filter_presets.py src/job_tracker_api/services/export.py
last-reviewed: 8b6c60eb171d9e565ccb80f9547215e44edde5fd
---

# Jobs, matching, presets, export

## Product purpose

The job-search side of the tracker: scraped/manual job postings the user filters and ranks against their resume/portfolio, plus saved filter presets and a CSV/JSON export of applications for spreadsheets/backup.

## Jobs (`/api/jobs`)

- CRUD + `GET /api/jobs/stats`; Bearer auth; bounded pagination (`limit` 1–200, `offset` ≤ `MAX_PAGE_OFFSET`=1M — oversized → 422).
- Filters: `source`, `level`, `area`, `location`, `remoteOnly`, `maxAgeDays`, `sort`, `tag`, `preset=profile`. Jobs carry normalized slug `tags` on create/patch/response.
- Dedup on `url` OR `(source, externalId)` → 409 conflict. Upserts during ingestion go through `JobRepository.upsert_seen` instead.
- `JobLevel.UNKNOWN` exists because scraped postings rarely state seniority — don't "fix" it by guessing; filters treat it like any level.
- `JobSource` covers Brazilian boards (gupy, solides, empregos_com_br, sine_bahia, casa_do_trabalhador) + remote/google_jobs/manual/other **plus `greenhouse` and `lever`** (config-driven board fetchers — see automation.md); `classify_area` derives `JobArea` for ingestion.
- `GET /api/jobs/duplicates` returns fuzzy duplicate-opening groups across sources (`domain/job_dedup.py`): company names compared after stripping legal suffixes, titles as word multisets with synonym folding/typo tolerance, capped at `MAX_DUPLICATE_GROUPS`/`MAX_DUPLICATE_SCAN`. **Read-only — it never merges or closes rows**; a human reviews (ADR 0036).

## Match scoring (`/api/jobs/{id}/match`, `/api/applications/{id}/match`, `POST /api/match`)

- Deterministic runtime scores via `domain.matching.score_match` — algorithms `keyword`/`tfidf`/`hybrid` (default `hybrid`). **Scores are computed per request and NEVER stored** (ADR 0015; match-aware ingestion only prioritizes fetch/enrichment order — see automation.md).
- Engine v2 (ADR 0038, research in `docs/ats-match-research.md`): the job side is a section-aware model — title/short-requirements/description/benefits sections with boilerplate stripping and per-field weighting; `hybrid` blends four components `keyword` 0.45 / `tfidf` 0.20 / `skill_coverage` 0.15 / `phrases` 0.20 (contiguous-phrase n-gram coverage). Requirement coverage is the dominant signal, which is why ingestion now populates `Job.requirements` on every scraped job (deterministic PT/EN section extractor in `domain/requirement_extract.py` — see automation.md). Lexicon is pt-BR aware with plural stemming (`matching_lexicon.py` + `matching_stopwords.py`, split for the module cap). `MatchResult.components` is an additive `Mapping[str, int]` of the four component scores — contract otherwise unchanged.
- Baseline resolution is unchanged: application resume → portfolio documents fallback; `MatchService` resolves candidate docs then scores.
- Matching internals are split for the module-size gate: `matching_engine.py` owns the score primitives, `matching_tfidf.py` the TF-IDF vectors (module-cap split), `matching_extract.py` turns jobs/candidate docs into section and token blobs, `matching_text.py` tokenizes through the curated alias/stopword tables in `matching_lexicon.py`, and `matching_types.py` holds the public score types. Keep all of it deterministic (no wall-clock, no randomness); the extract/lexicon split landed for the module-size gate — preserve the split rather than re-merging.
- Candidate text folds in basics/experience/projects/`skill_groups` (category + items) plus `doc.summary` — the summary now counts for BOTH portfolio and resume baselines (previously resume-only). Within projects only title/summary/highlights and `technologies` feed scoring: `category`, `topics`, `featured`, `stars` stay in the stored document contract but are inert — the job-tracker editors no longer expose them, so they must not influence scores (acf30f9). `skill_groups[].category` is an open slug string (any `[a-z0-9-]` via `clean_skill_group_name`), not a closed enum — see skills.md.
- `POST /api/match/rank` batch-scores up to `MAX_RANK_JOB_IDS` jobs against ONE resolved baseline (application resume or best portfolio locale), sorted score desc then job id asc; missing job ids are skipped. `jobIds` entries are bounded `1..ID_MAX` via `JsonId` (`api/schemas/common.py` — note `Field` must precede `BeforeValidator` or the emitted OpenAPI keys become `ge`/`le`, which contract fuzzers ignore).

## Salary benchmarking (`/api/jobs/{id}/salary-benchmark`, `/api/applications/{id}/salary-benchmark`)

- Runtime-only (same precedent as match scoring, ADR 0015): `services/salary_benchmark.py` orchestrates repositories; all statistics live in `domain/salary_benchmark.py` (percentiles, confidence tiers, formatting) and `domain/salary_norm.py` (period annualization monthly×12/hourly×2080 + FX via `FxRateProvider` in `infrastructure/fx_rates.py`). Never persisted — ADR 0046.
- Peers are scoped by `area`/`level`/`remote`/location bucket (BR vs US/global vs city) and `posted_at` recency (`maxAgeDays`, default 365). Currency/period do NOT filter candidates — peers in other units are normalized to the target `?currency`/`?period` first; unconvertible rows are excluded, `unknown` period rows are excluded outright.
- Response carries `suggestedMin/Max/Mid` (P25/P50/P75 of peer midpoints), `confidenceTier` (high ≥10, medium 4–9, low 1–3, none = 0), per-source breakdown, and `stats: null` on empty samples — zero fabricated numbers.
- Jobs carry `salaryPeriod` (`annual|monthly|hourly|unknown`, default `unknown`) end-to-end: `IngestedJob` → `JobDraft`/`JobPatch` → `JobModel` (migration `0014_interactions_salary_period`) → `JobResponse`. Parsers emit it from structured fields (Greenhouse `pay_input_ranges` via `pay_transparency=true`, Lever `salaryRange`) or `parse_salary_from_text` markers (`/yr`, `por mês`, `per hour`); older rows stay `unknown` and never enter benchmarks.
- `SalaryBenchmarkService.resolve_salary_expectation(job, facts)` feeds apply-fill: explicit compensation `profile_fact` → job's disclosed range → benchmark P50, returned as `SalaryExpectationResolution(value, source, confidence, benchmark)`; `apply_fill.py` injects it into the `salary_expectation` slot.

## Filter presets (`/api/filter-presets`)

- Named, scoped (`jobs`|`applications`) blobs of list-filter params. Payload keys whitelisted per scope; values restricted to JSON scalars; unique `name` → 409 (ADR 0022).

## Export (`/api/export/applications`)

- `format=csv|json`, bounded at 10,000 rows with `X-Export-Truncated` header when capped; deterministic ordering. Accepts the same filters as `GET /api/applications`. CSV is RFC 4180 + UTF-8 BOM; JSON is a flat array (ADR 0023). Lives in `services/export.py` + `domain/export.py`.

## Pitfalls

- Query-count budgets are asserted in tests (`QueryCounter`): e.g. `GET /api/jobs` ≤ 3 DML, stats ≤ 2 — new list endpoints need equivalent assertions (see AGENTS.md §9).
- `remoteOnly`, `maxAgeDays`, `preset=profile` interact — check `domain/job_filters.py` `evaluate_filter_result` before assuming filter semantics; ingestion re-evaluates stored results via `POST /api/ingestion/reevaluate` (bounded 10k jobs).
- `scripts/match_eval.py` scores the portfolio baseline against newest ingested jobs per source and prints score histograms + matched/missing term reports — the before/after measurement tool for engine changes. Dev tool only (needs a live DB, non-deterministic); deliberately NOT wired into `verify_all`.
- Parser loss masqueraded as low scores before engine v2 — when a score looks wrong, check whether the job's stored `description`/`requirements` are thin (parser problem) before suspecting the engine. `match_eval.py` per-source histograms are the triage tool.

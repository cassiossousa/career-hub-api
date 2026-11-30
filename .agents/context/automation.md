---
area: automation
paths: src/job_tracker_api/api/routes/ingestion.py src/job_tracker_api/api/routes/apply_runs.py src/job_tracker_api/api/routes/facts.py src/job_tracker_api/services/ingestion.py src/job_tracker_api/services/apply_*.py src/job_tracker_api/services/profile_facts.py src/job_tracker_api/domain/apply_generic_form.py src/job_tracker_api/domain/apply_fill.py src/job_tracker_api/domain/apply_urls.py src/job_tracker_api/domain/apply_run_status.py src/job_tracker_api/domain/apply_answers.py src/job_tracker_api/infrastructure/ingestion_*.py src/job_tracker_api/infrastructure/ats/ src/job_tracker_api/infrastructure/llm.py src/job_tracker_api/apply_worker.py src/job_tracker_api/ingestion_worker.py
last-reviewed: a5ac7e0d115f461e9079bc24fa127450359786dc
---

# Automation: ingestion, apply runs, LLM drafts, facts

## Product purpose

The pipeline that does the busywork: scrape job boards into the jobs table, inspect employer ATS application forms, draft answers with an LLM, and track each automated apply attempt through human review. **Submission is always manual** — no code path ever posts to an ATS (ADR 0032).

## Ingestion (`/api/ingestion/*`, `ingestion_worker.py`)

- `POST /api/ingestion/runs` triggers a run; `GET /api/ingestion/runs[/{id}]` audits; `POST /api/ingestion/reevaluate` re-runs filter evaluation over stored jobs (bounded 10k).
- `IngestionService` orchestrates fetch → validate → filter-evaluate → upsert (`JobRepository.upsert_seen` dedup) → audit run row. Fetchers live in `infrastructure/ingestion_fetchers.py` (remote boards + `build_fetchers` registry) + `ingestion_fetchers_br.py` (Brazilian sources: Sólides MCP, Empregos.com.br, Cate SP, Gupy public portal — split for the module cap) + `ingestion_fetchers_google.py`/`ingestion_parsers_google.py`/`ingestion_parsers_gupy.py` + `ingestion_parsers*.py`/`ingestion_fetchers_boards.py`/`ingestion_parsers_boards.py` + `ingestion_http.py`/`ingestion_mcp.py`. New parsers should reuse the shared `_parse_iso_datetime` (naive → UTC) in `ingestion_parsers.py` rather than re-implementing date coercion.
- **Ingestion truth (ADR 0038)**: parsers keep every field the source actually exposes — SerpApi `job_highlights`/`salary`/`posted_at`, Lever `lists`+`salaryRange`, RemoteOK tags, Greenhouse company/departments/dates, Empregos score/benefits/pcd/qualifications, Gupy deadline/disabilities. Where listings truncate descriptions, fetchers do bounded detail fetches (Cate sidebar, Sólides `detalhar_vaga`) under politeness caps. `services/ingestion_draft.py` `to_job_draft` maps `IngestedJob` → `JobDraft` (area classification, filter evaluation, `extract_requirements`) — split from `services/ingestion.py` for the module cap.
- **Requirement extraction on every ingest**: `domain/requirement_extract.py` deterministically recovers requirement sections ("Requisitos", "Requirements", "Diferenciais", … — PT-BR + EN heading lexicon, pure stdlib, classifications always `UNPROVEN`) into `JobDraft.requirements`, bounded by `REQUIREMENTS_MAX_COUNT`. Opt-in LLM enrichment (`llm_requirement_extraction_enabled`, `services/requirement_extract_llm.py`) patches only jobs whose heuristic extraction found few requirements, under a per-run cap + process-local token budget — failure-isolated (any error → heuristic output stands). Unlike apply drafts there is NO `application_events` audit anchor, so the token budget is per-process, not global.
- **Match-aware ingestion is prioritization only**: Empregos `keyword` queries ride ES relevance onto `IngestedJob.source_score`, Google Jobs adds a second billed match query (`INGESTION_GOOGLE_JOBS_MATCH_QUERY`), Sólides uses `buscar_vagas_por_perfil` (`INGESTION_SOLIDES_PROFILE_CONTEXT`, `INGESTION_SOLIDES_SEARCH_QUERIES`), Empregos keywords via `INGESTION_EMPREGOS_KEYWORDS`. Native ordering feeds enrichment budgets; scores are never persisted (ADR 0015). All knobs default empty/off → honest unsupported/`failed` posture unchanged.
- **Config-gated sources**: `build_fetchers(http, live=…, greenhouse_boards=…, lever_companies=…, google_jobs_*)` takes per-source config kwargs; empty config → `IngestionUnsupportedError` → honest `failed` run, never fabricated data. Google Jobs uses the SerpApi `google_jobs` engine — `INGESTION_GOOGLE_JOBS_API_KEY`+`_QUERY` required, `_LOCATION`/`_GL` optional; the key rides in the query string, so `GoogleJobsFetcher` scrubs it from `FetchError` messages before they reach `ingestion_runs.error`. Only SINE Bahia (login-gated) and `OTHER` remain truly unsupported.
- **Board fetchers** (ADR 0036): `GreenhouseBoardsFetcher`/`LeverBoardsFetcher` aggregate config-listed boards (`INGESTION_GREENHOUSE_BOARDS`, `INGESTION_LEVER_COMPANIES` comma-separated → `Settings.greenhouse_boards`/`lever_companies`) against the providers' public JSON APIs. `full_enumeration=False` — a config edit must never mass-close jobs. Empty config → `IngestionUnsupportedError` → honest `failed` run.
- **Salary parsing pitfall (Sólides)**: salary labels go through the separator-aware `_parse_amount` in `ingestion_parsers_solides.py` — the MCP emits US-style dot decimals (`6878.65`) while postings may carry BR format (`6.878,65`); cents are truncated to integer BRL, and a lone dot is a decimal mark only before exactly two digits. `Até R$ X` maps to open `salary_max`, `A partir de R$ X` to open `salary_min` — never fabricate an exact salary from a one-sided bound; `Não informado` stays `(None, None)`.
- `services/factory.build_ingestion_service(session, settings)` is the single wiring point shared by the API dependency and `ingestion_worker` — source config can't drift between the two trigger paths. It also injects `requirement_extractor=build_requirement_extractor(settings, http=http)` (from `services/factory_llm.py`).
- `INGESTION_LIVE_FETCH=false` forces the unsupported-source posture for ALL sources (fuzz uses it).
- `python -m job_tracker_api.ingestion_worker [--interval N]` shares `IngestionService` with the API — workers and endpoints are two triggers over the same logic (ADR 0024); compose profile `ingestion`, GitHub Actions schedule.

## Apply runs (`/api/applications/{id}/apply`, `/api/apply-runs*`)

- State machine (`domain/apply_run_status.py` — statuses, transitions, `ApplyReviewAction`s; `domain/apply_runs.py` keeps the run entity, draft/patch types, and repository protocol): `queued → inspecting → ready_for_review → approved → submitted`, plus `needs_human`/`failed` parking states and the extension-fill chain `awaiting_fill → filling → filled` (below). Review actions include approve/reject/`mark_submitted`/`fill_with_extension`.
- Deterministic answer resolution lives in `domain/apply_answers.py`; `domain/apply_answer_slots.py` owns field-text normalization + canonical-slot matching (module-cap split — keep the two consistent when adding slots).
- Worker (`apply_worker.py`) claims `queued` runs via `ApplyRunService.claim_queued` (atomic), inspects the form, parks at `ready_for_review`; commits after each run so a crash never loses a claimed run's outcome. Approved runs are NEVER claimed — the human submits on the employer site and records it via `mark_submitted`.
- **Generic checklist fallback** (ADR 0037): when the ATS adapter can't produce a form (`AtsUnsupportedError`) or returns an empty inspection, the processor substitutes `domain/apply_generic_form.py` `generic_inspection()` — a canonical ~20-field checklist (personal info, links, eligibility, attachments, EEOC, two free-text prompts) keyed so the deterministic resolver maps fields onto canonical slots. All fields are `required=False` — it's an advisory packet, never a validated form, so the approve gate can't block on missing facts. The run's `result` records `formSource: "generic"`; `AtsFetchError` still parks the run `FAILED`.
- **Politeness** (ADR 0034): `services/apply_politeness.py` `ApplyInspectLimiter` enforces per-domain + global DAILY inspection budgets (`APPLY_INSPECT_*_DAILY_LIMIT`) plus random jitter between runs (`APPLY_INSPECT_JITTER_SECONDS`). Exhausted budget re-queues the claimed run `inspecting → queued` — never fails it.
- **Dedup guard**: `ApplyRunReviewer._approve` rejects runs whose application already left `saved` (`already_applied`) — approval is the commit point for manual submission.
- Deploy: `render.yaml` cron service runs the worker every 15 min (drain-once); compose profile for local. Both entrypoints run `run_pending_migrations` at start (see platform.md).
- Routes: list/get/patch runs, `POST /{id}/redraft` (re-run LLM draft), `GET /{id}/artifacts/{name}` (resume/cover-letter files for manual upload).

## Extension fill — "Almost Apply" (ADR 0039, staged/in progress at last review)

- A browser extension in a **separate repo** (`almost-apply`, WXT+React+TS, Firefox-first) drives the employer's JS-wizard form inside the user's own logged-in browser up to — never including — the submit button. The API stays the source of truth for runs/answers/facts; the extension is just a client holding the same interim `API_KEY` (same caveat as the web app).
- New statuses `awaiting_fill → filling → filled` are all ACTIVE (block a second enqueue — migration `0012_apply_fill` extended the partial unique-index predicate; status is a free-text column, no CHECK). `mark_submitted` accepts `filled` alongside `approved`.
- Endpoints (`ApplyFillService` in `services/apply_fill.py`, wired via `get_apply_fill_service`): `GET /api/apply-runs/{id}/fill-plan` returns run + `applyUrl` + flat canonical-slot map in ANY status; `POST .../fill-claim` does `awaiting_fill → filling` and returns the same plan; `POST .../fill-report` is only legal while `filling` — per-field progress merges into `result.fillReport`, `done` → `filled`, `blocker` → `needs_human`. Progress merges (not replaces) `result`, same rule as `_mark_submitted`.
- `fill_with_extension` is a review action (`services/apply_review_fill.py`, split from `apply_review` for the module cap): same required-field + option-membership checks as approve, persists any answer edits sent with it. `domain/apply_answers.slot_values` resolves every `CANONICAL_SLOTS` entry facts-first else portfolio basics; `services/apply_basics.resolve_basics` (extracted from `apply_processor`) is the shared precedence — the fill service degrades to facts-only slots when no resume/portfolio basics exist.
- `domain/apply_urls.apply_url_for(provider, job_url)` maps provider job URLs to the real application-form URL — only Sólides has a distinct wizard (`{company}.vagas.solides.com.br/vaga/{id}` → `perfil.vagas.solides.com.br/curriculo?vacancyId={id}`); other providers return the job URL unchanged. `ApplyProvider.SOLIDES` was added for `solides.com.br` host detection.
- Sólides has no server-side form inspection (login-gated wizard), so its runs keep the generic checklist; the extension discovers real fields at runtime and matches them to canonical slots. Coverage telemetry accumulates in `result.fillReport` — no new tables.
- Events: `apply_fill_requested`/`apply_fill_started`/`apply_fill_completed`/`apply_fill_blocked` kinds appended like the other apply events — keep them in the same transaction.

## ATS adapters (`infrastructure/ats/`)

- `HttpAtsGateway.inspect(provider, url)` routes to provider adapters — only documented public application APIs get real adapters: `greenhouse`, `workable`. Unsupported providers / empty inspections now fall back to the generic checklist (above); they no longer park at `needs_human`. There is intentionally NO submit path (ADR 0030).

## LLM answer drafts (`services/apply_llm*.py`, `infrastructure/llm.py`)

- One batched completion per run drafts only unanswered FREE-TEXT fields; canonical questions (work authorization, salary, demographics) are never LLM-answered — they come from profile facts or stay blank for the human reviewer.
- `redraft` replays the completion for runs awaiting review, replacing only `ai`-sourced answers; cover-letter drafting is separate (`apply_llm_cover.py`).
- **Cover-letter fallback** (ADR 0033): when no LLM draft is available (unconfigured, budget-exhausted, gateway failure) the processor renders a deterministic plain-text template (`domain/apply_artifacts.py` `cover_letter_template` from job + resume + portfolio basics) and proposes upload fields with an honest `template` answer source. LLM drafts and persisted letters still win.
- Every attempt appends an `apply_llm_draft` application event with prompt HASH + token counts — never the raw prompt (ADR 0031).
- LLM-backed builders (`llm_configured`, `build_llm_answer_drafter`, `build_apply_answer_drafter`, `build_resume_tailoring_drafter`) live in `services/factory_llm.py`; plain service builders stay in `services/factory.py` (module-cap split).

## Profile facts (`/api/facts`)

- Key→value canonical answers for employer forms (`FactCategory`-categorized); `GET|PUT|DELETE /api/facts[/{key}]`, list with `?category=`. Feeds `resolve_answers` when drafting.

## Pitfalls

- `claim_queued` must stay atomic (`with_for_update`) — two workers must never inspect the same run.
- Determinism/audit: run rows + events are the audit trail; don't add side effects that bypass them.
- `PoliteHttpClient` is the shared HTTP layer for fetchers and ATS adapters — reuse it, don't open raw sessions.
- `ApplyRunReviewer._mark_submitted` merges `result` rather than replacing it so inspect-time metadata (`formSource`, LLM event refs) survives the `submittedBy: "manual"` transition — keep new terminal transitions merge-style.

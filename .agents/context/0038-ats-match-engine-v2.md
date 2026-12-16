# ADR 0038 — ATS-grade match scoring: ingestion truth + engine v2

## Status

Accepted

## Context

Match scores were systematically low for ingested jobs. A full audit
(`docs/ats-match-research.md`, ~30 external sources surveyed) found the
causes split across two layers:

- **Data starvation (ingestion)**: parsers discarded useful API fields;
  Cate descriptions were address+tags only; Sólides listing descriptions
  truncated; Lever `lists[]`/salary dropped; ingested jobs never populated
  `requirements`, leaving the weighted-requirement machinery dead.
- **Algorithm gaps (engine)**: boilerplate dilution of job terms,
  degenerate per-pair IDF corpus, no phrase/field weighting, no pt-BR
  morphology, 9-entry alias table, broken `skill_coverage` fallback basis.

## Decision

**Ingestion (Phases 1–3)**

- Parsers consume the real API surface verified live: SerpApi
  `job_highlights`/`detected_extensions`/salary/relative dates, RemoteOK
  `tags`, Lever `lists`/`descriptionBodyPlain`/`additionalPlain`/
  `salaryRange`, Greenhouse `company_name`/`departments`/`first_published`,
  Empregos `score`/`benefits`/`pcd`/`requiredQualification`/`contractForm`,
  Gupy `disabilities`/`applicationDeadline`.
- Bounded detail fetches where listings truncate: Cate
  `get_vaga_descricao_sidebar` (≤150/run) and Sólides `detalhar_vaga`
  (≤100/run, shared across queries).
- `IngestedJob` gained `currency`, `contract_type`, `source_score`
  (prioritization metadata only — never persisted, ADR 0015 stands).
- `domain/requirement_extract.py`: deterministic PT/EN section parser
  emits `Requirement` tuples (required weight 7, nice-to-have 3,
  classification `UNPROVEN`) for every ingested job in `_to_draft`.
- Opt-in LLM pass: `llm_requirement_extraction_enabled` + `llm_*` config
  builds `LlmRequirementExtractor` (OpenAI-compatible gateway, JSON
  `{required, preferred}` response, ≤25 jobs/run, process-local monthly
  token budget — ingestion has no application to anchor the
  `application_events` ledger, a documented limitation). Heuristic output
  remains the fallback on any LLM failure.
- Match-aware ingestion, config-gated, prioritization only: Empregos
  `INGESTION_EMPREGOS_KEYWORDS` (≤5 keywords × pages, deduped), Google
  Jobs `INGESTION_GOOGLE_JOBS_MATCH_QUERY` (extra billed SerpApi query,
  default off), Sólides `INGESTION_SOLIDES_PROFILE_CONTEXT` +
  `INGESTION_SOLIDES_SEARCH_QUERIES` (`buscar_vagas_por_perfil`, verified
  live — Sólides explicitly delegates scoring to the caller).
  `source_score`/result ordering feeds the bounded LLM-enrichment budget;
  no score is ever persisted.

**Engine (Phase 4)** — `MatchResult` contract unchanged; `components`
gained a `phrases` key (frontend renders unknown keys verbatim, verified
in career-hub `MatchPanel`).

- Boilerplate exclusion: `_job_body_text` strips benefits/about/legal/
  how-to-apply sections via the requirement-extractor heading lexicon;
  all job text consumers (terms, TF-IDF docs, reported terms) use it.
- Field-weighted keyword coverage: title tokens weigh 3× body tokens.
- Phrase component: content-token 2–3-grams over title + short
  requirement texts vs the candidate stream.
- Skill coverage basis = requirement terms, falling back to title terms
  only — never all job terms.
- pt-BR: ~90-entry curated alias table (role nouns, skill/domain terms,
  seniority `jr/sr/pleno`, languages) + plural rules (`-coes`→`-cao`,
  `-eses/-ises/-oses`→singular) that leave English `-ses` intact;
  folded stopword completion (`nao`, `voce`, `etc`, boilerplate terms,
  work-modality tokens).
- Candidate side: portfolio `languages` now extracted (previously
  resume-only); project `topics` join sections and skill texts.
- Hybrid weights rebalanced to four components:
  `0.45·keyword + 0.20·tfidf + 0.15·skill_coverage + 0.20·phrases`.
  `keyword`/`tfidf` algorithms unchanged in shape.

## Consequences

- Scores should rise for real ingested jobs: requirements now populate,
  boilerplate no longer dilutes denominators, pt-BR postings match
  cross-language candidates.
- `phrases` appears in `components` for every algorithm result;
  career-hub displays the raw key until an i18n label is added (follow-up,
  frontend scope).
- Deferred, documented in the research doc: BM25 saturation (C3 — the
  per-pair corpus stays degenerate; cosine already length-normalizes),
  negation/seniority/`JobLevel`/`posted_at` signals (C8), score banding
  (C10 — int-score contract kept), candidate company/location token
  exclusion (C11 — evaluated, neutral-to-noise, skipped).
- `scripts/match_eval.py` is the dev-tool histogram reporter for
  before/after measurement; deliberately not a gate.

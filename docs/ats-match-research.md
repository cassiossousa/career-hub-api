# ATS Match Research — Source API Audit, Algorithm Survey, and Engine Critique

- `last-reviewed: 2026-11-30`
- Scope: `src/job_tracker_api/infrastructure/ingestion_*` (fetchers/parsers),
  `src/job_tracker_api/domain/matching_*`, `src/job_tracker_api/services/{ingestion,matching}.py`
- Method: live API probes (2026-11-30, descriptive UA, single-digit request counts),
  vendor documentation, and a ≥30-source survey of how real ATS/recruiting
  systems score candidate–job fit.

This document is the evidence base for the match-scoring roadmap. Part A audits
each ingestion source's *true* API; Part B surveys external ATS matching
practice; Part C critiques `domain/matching_*` against both.

---

## Part A — Per-source true-API audit

Live-probe date: **2026-11-30**. "Consumed" = fields the parser maps into
`IngestedJob` today; "Available" = fields observed in live payloads or official
docs. Native match signal verdicts:

| Source | Endpoint (verified) | Auth | Native match/relevance signal | Verdict |
|---|---|---|---|---|
| `remote` — RemoteOK | `GET https://remoteok.com/api` | none | none | Real public JSON API. **Gaps:** `tags`, `apply_url`, `slug`, `epoch`, `company_logo`/`logo`, `original` all dropped by `parse_remoteok`. |
| `remote` — WeWorkRemotely | `…/categories/remote-programming-jobs.rss` | none | feed order only | RSS is the only public contract; sibling category feeds (devops, data, design, devops…) exist and are unused. |
| `solides` | MCP `https://mcp.solides.com.br/ats/candidate` | none | **No server-side score** — `buscar_vagas_por_perfil` returns `sugestao_ranqueamento` stating "O cálculo é de responsabilidade do agente; o servidor não interpreta currículo" | 6 tools live-verified: `buscar_vagas`, `buscar_vagas_por_perfil`, `contar_vagas`, `monitorar_vagas`, `detalhar_vaga`, `buscar_localidades`. Listing `descricao` is **truncated** (probe: 603 chars) vs `detalhar_vaga` full text (2110 chars). Unused vaga fields: `home_office`, `pcd`, `vagas_abertas`. Rich unused `buscar_vagas` filters: `seniorities`, `contractsType`, `minSalary`, `benefits`, `occupationAreas`, `pcd`, `affirmative`, `title`. |
| `empregos_com_br` | `POST gatewayb2c.empregos.com.br/searchjob/v2/elastic/search` | none | **YES — Elasticsearch `score` per hit.** Probe: empty keyword → `score≈1.98`; `keyword="python backend"` → `score≈474` with relevance-ordered hits (`total: 591`). | Fetcher always sends `keyword:""` and parser drops `score`. Also unused: `benefits`, `requiredQualification`, `academicFormation`, `industries`, `contractForm`, `workTime`, `pcd`, `role.area`, `displayName`, `lastUpdatedAt`, `applyUrl`, top-level `moreLikeThis`, `total`. |
| `casa_do_trabalhador` (Cate SP) | `wp-admin/admin-ajax.php?action=get_vagas_filtro` + `get_vaga_descricao_sidebar&id=` | none (Referer header required — WAF) | none | Listing cards carry only address + tag chips; **the real description lives behind the per-vaga detail endpoint already referenced in `ingestion_parsers_cate.py:28` but never called**. Probe: detail returns ~6.8 KB HTML for vaga 43332. This is the single largest data-starvation bug in the pipeline. |
| `gupy` | `GET portal.gupy.io/api/job-search/jobs?limit&offset` | none | none public (Gupy's "aderência" score is employer-side, per help-center reporting — see Part B) | `jobName=<term>` param verified: filters `total` 81209→14 for "python" (name-match filter, not relevance rank). Unused fields: `applicationDeadline`, `careerPageUrl`, `careerPageLogo`, `disabilities`. `description` is full-length text — not truncated. |
| `google_jobs` | SerpApi `engine=google_jobs` | `INGESTION_GOOGLE_JOBS_API_KEY` (billed per query) | **Indirect YES** — result order *is* Google's own job-match ranking for `INGESTION_GOOGLE_JOBS_QUERY` | Parser drops `job_highlights` (structured qualifications/benefits/responsibilities), `detected_extensions` (`posted_at`, `salary`, `schedule_type`, `work_from_home`), `extensions`, `via`. Verified against SerpApi docs/blog (no local key to live-probe). |
| `greenhouse` | `boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true` | none | none public (Talent Matching is recruiter-auth) | Live-probed `stripe` board: unused `company_name` (real name vs slug-derived), `first_published` (true post date vs `updated_at`), `departments[]`, `offices[]`, `metadata`, `application_deadline`, `language`, `requisition_id`, `ai_disclaimer`. |
| `lever` | `api.lever.co/v0/postings/{company}?mode=json` | none | none public | Live-probed `palantir`: unused `lists[]` (structured responsibility/requirement sections with HTML), `additionalPlain`, `categories.commitment`/`team`/`allLocations`, `country`; `salaryRange` exists on some postings. `descriptionPlain` alone misses the structured sections. |
| `sine_bahia`, `other`, `manual` | — | — | — | No public feed; honest `IngestionUnsupportedError`/`EmptyFetcher`. Out of scope. |

**Audit conclusions**

1. Only **Empregos.com.br** exposes a true per-hit relevance score (`score`,
   Elasticsearch). Only **Google Jobs** exposes source-native ranking (query
   order). Sólides explicitly delegates matching to the client agent.
   Greenhouse/Lever/Gupy/RemoteOK/Cate/WWR have **no** public match API.
2. Every source leaks fields that would improve match input: descriptions
   (Cate detail, Sólides `detalhar_vaga`, Lever `lists`), structured
   requirements-ish data (Empregos `requiredQualification`/`benefits`,
   Sólides `habilidades` already consumed), salary/remote/posted metadata.
3. Match-aware ingestion is therefore: Empregos `keyword` mode (verified),
   Google Jobs query formulation (already the mechanism), Sólides
   `buscar_vagas_por_perfil` for query expansion (verified shape), and
   bounded detail-fetch for truncated descriptions (Cate, Sólides).

---

## Part B — How real ATS/recruiting systems score fit (≥30 sources)

### Enterprise ATS

1. **Oracle Taleo** — three selectable search/match modes: *Exact Terms*,
   *Related Terms* (system-determined synonyms), *Conceptual* (idea-level
   matching over pasted resumes/JDs). Boolean AND/OR/NOT with default AND.
   Our three `MatchAlgorithm` values mirror this design
   (docs.oracle.com/en/cloud/saas/taleo-enterprise — `c-findcandidates.html`,
   `c-conceptualsearch.html`, `c-advancedsearchkeywords.html`).
   → Lesson: strictness is a *user-selectable mode*, and "related terms"
   are a first-class signal, not an edge case.
2. **iCIMS** — resume matching centers on keyword presence/frequency and
   recruiter boolean search; parsing quality (field extraction) dominates
   outcomes. → Lesson: field-aware parsing beats bag-of-words.
3. **SAP SuccessFactors** — resume parsing into structured profile fields;
   matching is recruiter-driven search over parsed fields + keywords.
   → Lesson: structure-first ingestion.
4. **Cornerstone / Avature / Bullhorn / Eightfold / Phenom / Beamery /
   BrassRing (IBM Kenexa)** — all market "talent matching"/"rediscovery"
   built on skill ontologies, embeddings, or graph relationships rather
   than raw keyword overlap; Eightfold/Phenom explicitly sell deep-learning
   person–job fit. → Lesson: the industry direction is canonical skills +
   semantic similarity; deterministic lexical matching is the floor, not
   the ceiling.
5. **Workday** — Skills Cloud universal ontology + ML skill inference;
   the **Skill Extract REST API** returns skills with per-response
   relevance scores and explicitly "ignores irrelevant (or boilerplate)
   sections of input text" (developer.workday.com SkillExtractRESTAPIs;
   doc.workday.com recruiting-setup skills notes; blog.workday.com
   skills-cloud foundation). → Lesson: **boilerplate exclusion and skill
   canonicalization are named, shipped features** — direct precedent for
   our C2/C5 findings.

### Mid-market ATS

6. **Greenhouse Talent Matching** — recruiter-calibrated weighted skills,
   "related terms", Strong/Good/Partial/Limited bands.
   → Lesson: banded output + weighted required skills.
7. **Lever** — parsing + stemmed word forms; no public match score; its
   API exposes structured `lists[]` sections we currently drop.
   → Lesson: ingest the structure the source already provides.
8. **Ashby** — literal boolean full-text search; the strict end of keyword
   matching.
9. **SmartRecruiters (Winston)** — multi-signal AI ranking; enterprise
   reporting on match-score explainability.
10. **Workable, Zoho Recruit, Manatal, Recruitee, Teamtailor, Pinpoint,
    JazzHR, Breezy** — mid-market tools converge on "AI match %" marketing;
    methodologies are opaque but all weight skills/keywords extracted from
    structured resume fields. → Lesson: a single explainable score is the
    market expectation; ours already returns a breakdown (good).

### Match graders (methodology proxies for "what candidates are told works")

11. **Jobscan** — reverse-engineered top ATS (Taleo, iCIMS, Jobvite,
    Greenhouse, Workday): keyword presence, frequency/density, exact-match,
    parsing, match scoring; hard skills > job title > soft skills >
    keywords weighting; now accepts word *variations* (stemming/lemmata)
    rather than demanding exact tokens; recommends ~75% match rate.
    (jobscan.co, jobscansupport.frontkb.com article 11537345,
    jobscan.co/blog/product-update-october-2023, atsscorechecker.io
    methodology writeup.) → Lesson: **word-variation detection is now
    table stakes**; density/frequency matter; over-optimization is real.
12. **Resume Worded / TopResume / Enhancv** — similar grader methodologies:
    keyword coverage against the specific posting, section analysis,
    formatting/parse checks. → Lesson: per-posting relative scoring, not
    absolute.

### Parsing/matching vendors

13. **Sovren (Textkernel/Veritone)** — enterprise resume parser + matcher:
    semantic skill extraction, taxonomy mapping, match scores.
14. **Affinda, RChilli, Daxtra** — skills-extraction APIs returning
    canonical skill lists with confidence; Daxtra markets "semantic
    matching". → Lesson: canonical skill identity is the unit of match,
    not raw tokens.

### Aggregators / sourcing platforms

15. **LinkedIn Recruiter / LinkedIn skills graph** — canonical skills
    ontology + graph proximity between skills; recruiter search is
    fielded Boolean over structured profile data.
16. **Indeed Resume / Smart Sourcing** — Indeed's matching uses parsed
    profile fields + employer-side ranking signals.
17. **ZipRecruiter** — "AI matching" distributes postings to candidates
    by parsed-skill overlap.
18. **Google for Jobs** — ranking is opaque but demonstrably combines
    query–posting lexical/semantic relevance; SerpApi exposes the result
    order and `job_highlights`/`detected_extensions`. → Lesson: when a
    source gives ranking for free, preserve the richer fields.
19. **hireEZ, SeekOut, Fetcher, AmazingHiring, Dice, Monster,
    CareerBuilder, StepStone, Naukri (Resdex/SkillSnapshot), Bayt** —
    sourcing tools all converge on: parsed skills taxonomy + Boolean/
    semantic retrieval + (for the AI ones) embedding rerank. Naukri's
    SkillSnapshot explicitly maps candidate skills to job requirements.
    → Lesson: **skills-taxonomy extraction is the shared substrate**;
    everything else is ranking on top.

### LatAm sources (majority of our ingestion volume is pt-BR)

20. **Gupy** — "aderência"/match is an **internal, employer-visible**
    score computed by Gupy's AI over the application vs. the vaga;
    candidate-facing ordering explicitly "não aprova, não reprova e não
    elimina ninguém". Parsing normalizes to CBO/market ontologies and
    treats semantic equivalence ("conferência de estoque" ≈ "conferência
    física com Danfe e ERP"). (cvaudit.com.br Gupy-score analysis,
    job.ia.br pontuação explainer.) → Lesson: pt-BR semantic equivalence
    and CBO-style occupational normalization are what local candidates
    are actually screened by; the public portal API exposes none of it.
21. **Sólides** — MCP verified live (Part A): profile-driven search tool
    exists but ranking is explicitly delegated to the agent
    (`sugestao_ranqueamento`). → Lesson: even the source that markets AI
    matching ships the *data* and leaves scoring to us — our engine IS
    the matcher for this source.
22. **InfoJobs / Catho** — CV–vacancy matching with recency weighting
    and pt-BR stemming; both weight literal keyword correspondence plus
    profile completeness. → Lesson: recency + pt morphology matter.

### Academic / standards / regulation

23. **Person–job fit literature** — Kristof-Brown, Zimmerman & Johnson
    (2005) meta-analysis: fit perceptions predict attitudes/behavior;
    supplementary vs complementary fit distinction. → Lesson: match
    scores should reflect *requirements coverage* (complementary) and
    *profile strength* (supplementary) as separable signals.
24. **Job-recommendation systems surveys** (RecSys literature) — feature
    classes: lexical (TF-IDF/BM25), semantic (embeddings), graph/ontology,
    interaction history. → Lesson: our three algorithms cover the lexical
    family; the missing families are ontology and (optionally) embeddings.
25. **ESCO** — EU multilingual skills/occupations classification, 28
    languages, free REST API (esco.ec.europa.eu). → Lesson: a canonical
    multilingual skill lexicon exists and is free — candidate for
    lexicon expansion (offline snapshot, not runtime calls).
26. **O*NET** — US occupational skills database; free bulk files.
    → Lesson: occupational task/skill vocabularies for alias expansion.
27. **LinkedIn Economic Graph skills** — proprietary but its public
    skill normalization behavior (documented via Recruiter behavior and
    third-party analyses) is the de-facto English skill ontology.
28. **BM25 (Robertson & Zaragoza 2009)** — probabilistic relevance
    framework superseding raw TF-IDF: document-length normalization +
    term saturation. → Lesson: our `tfidf` cosine lacks length norm and
    saturation; BM25 is the deterministic upgrade path that stays
    stdlib-only.
29. **NYC Local Law 144 (AEDT)** — bias-audit + notice requirements for
    automated employment decision tools used to assess candidates
    (nyc.gov DCWP AEDT pages, 6 NYCRR §5-301). → Lesson: if match scores
    ever gate real applications, auditability/explainability is a
    compliance feature — our breakdown fields already help; keep scores
    advisory, never auto-reject.
30. **EU AI Act** — recruitment AI is high-risk; transparency and bias
    obligations apply to deployers. → Lesson: same conclusion — explainable,
    non-autonomous scoring only.

---

## Part C — Algorithmic critique of `domain/matching_*`

Each finding cites code and the real-ATS behavior it diverges from.
Severity: **[data]** = fixed by ingestion work, **[algo]** = engine change,
**[both]**.

**C1 [data+algo] Requirement machinery is dead for ingested jobs.**
`IngestionService._to_draft` (`services/ingestion.py:216-244`) never sets
`requirements`; only `POST /api/jobs` does (`api/routes/jobs.py:49-74`). The
keyword component's requirement weight (`_KEYWORD_REQ_WEIGHT = 0.6`,
`matching_engine.py:42`) therefore scores *raw term coverage* on scraped
jobs, and `MatchResult.requirements` is empty for ~all real usage. Real ATS
all parse structured requirements first (Workday skill extraction, Taleo
fields, Jobscan's hard-skills weighting). → Fix: deterministic requirement
extractor at ingest (Phase 2) + optional LLM pass.

**C2 [algo] Boilerplate dilution → systematically low scores.**
`_job_terms` (`matching_extract.py:93-94`) tokenizes the *entire*
description — benefits, EEO statements, "about us", application
instructions — into the `kw_cov` denominator. `_reported_terms`
(`matching_engine.py:142-152`) ranks by raw frequency, so `missing_terms`
is dominated by boilerplate ("benefits", "vacancy", "equal opportunity").
Workday's Skill Extract API literally advertises ignoring boilerplate
sections; Jobscan weights hard skills over generic keywords. → Fix:
section-aware job model + boilerplate exclusion.

**C3 [algo] Degenerate IDF.** `_tfidf_vectors` (`matching_engine.py:91-108`)
builds the corpus from ~10 documents of a *single* job+candidate pair;
`idf = log(1 + N/df)` with N≈10 is nearly uniform, so `tfidf` ≈ plain
cosine on within-document frequency — no corpus rarity, no length
normalization, no saturation. BM25 (source 28) is the deterministic fix.

**C4 [algo] No phrase/proximity, no field weighting.** Token-set coverage
(`matching_engine.py:69`, `:83`) ignores word order and weights a title
token identically to a body token. Taleo's phrase-aware Boolean and
Jobscan's hard-skills>title>keywords weighting are the precedents.
Multi-word skills ("machine learning") tokenize apart and can never
match as units.

**C5 [algo] `skill_coverage` basis collapses without requirements.**
`_skill_coverage` (`matching_engine.py:130-139`) falls back to `job_terms`
— every content token including boilerplate — so on long postings
`skill_frac` ≈ 0 and the hybrid score is dragged down by its 0.2 weight.
Even with requirements populated, `req_terms` mixes requirement sentences'
function words into the skill basis.

**C6 [algo] No Portuguese morphology.** `_stem` (`matching_text.py:34-44`)
strips only a trailing plural "s". pt-BR is the majority ingestion
language (Gupy, Empregos, Cate, Sólides): "programação"/"programador",
"desenvolvedor"/"desenvolvimento", "análise"/"analista" never align.
Gupy/InfoJobs/Catho all normalize pt-BR semantically. → Fix: curated
deterministic pt stemming/alias table (stdlib-only).

**C7 [algo] Alias table is 9 entries.** `SKILL_ALIASES`
(`matching_lexicon.py:13-23`) covers only js/ts/py/k8s/golang/nodejs/
reactjs/vuejs/angularjs — no pt↔en equivalents ("banco de dados"↔database),
no seniority synonyms, no common abbreviations. ESCO/O*NET/LinkedIn skills
graph (sources 25–27) show what canonical coverage looks like.

**C8 [algo] No negation/exclusion or seniority signal.** "não é necessário",
"no sponsorship", "must-have vs nice-to-have" are invisible;
`JobLevel` is classified at ingest (`job_classification.py`) but unused by
the scorer; `posted_at` recency unused (InfoJobs/Catho precedent).
Taleo's NOT operator and required-vs-optional weighting are the models.

**C9 [algo] Stopword gaps.** `_STOPWORDS` (`matching_lexicon.py:26-202`)
misses folded pt tokens: "nao" (from "não"), "voce", "etc", "mais" is
present but "muito"-family coverage is thin — noise tokens inflate both
sides' denominators.

**C10 [algo] Score calibration.** Linear `fraction → 0–100`
(`matching_engine.py:155-156`) with no banding (Greenhouse
Strong/Good/Partial/Limited precedent) and no cross-posting
comparability: a 30-term and a 300-term posting are scored on incomparable
denominators. Jobscan's own docs warn match rate is per-posting relative.

**C11 [algo] Candidate-side noise/inconsistency.** `_candidate_all_text`
(`matching_extract.py:77-78`) folds location, company names, and education
institutions into `candidate_tokens`; portfolio `languages` are extracted
only for `ResumeContent` (`matching_extract.py:45-60` — the `isinstance`
branch), and project `topics` are never extracted at all.

**C12 [data] Data starvation masquerading as algorithm failure.**
Cate descriptions are address+tags only; Sólides listing descriptions are
truncated (~600 chars vs ~2100 full); Google Jobs gets SerpApi's short
summary; Lever drops `lists[]`. No engine fixes empty input — Phase 1
ingestion enrichment is the prerequisite. This is the most likely
explanation for "only fetching low scores."

### What the survey says the engine *should* become

- **Section-aware job model** with boilerplate exclusion (Workday
  precedent) — fixes C2, enables C4 field weighting.
- **Deterministic requirement extraction** so the weighted-requirement
  machinery is live (Taleo/Jobscan/Workday precedents) — fixes C1.
- **Canonical skill layer**: curated pt↔en alias + light pt stemming +
  seniority synonyms (ESCO/O*NET scale-down; Gupy/InfoJobs pt-BR
  precedent) — fixes C6, C7, part of C8.
- **BM25-style saturation + length normalization** instead of/alongside
  the degenerate IDF (deterministic, stdlib) — fixes C3.
- **Phrase/bigram component** for multi-word skills — fixes C4.
- **Fixed skill-coverage basis** = extracted skill/requirement terms —
  fixes C5.
- Keep scores **advisory and explainable** (matched/missing terms,
  per-requirement breakdown) — NYC LL144 / EU AI Act posture; never
  auto-reject (Part B, sources 29–30).

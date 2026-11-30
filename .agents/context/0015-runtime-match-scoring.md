# ADR 0015: Runtime-only deterministic match scoring

Status: Accepted
Date: 2025-06-01
Amends: ADR 0010 (the writable `match_score` field is gone — scores are
computed at request time and never persisted)

## Context

ADR 0010 stored a writable `jobs.match_score` (0-100) placeholder so a
future matcher could land without an API redesign. That placeholder invited
the wrong invariant: a score that can be written, filtered, sorted, and
averaged as if it were data. Match scores are derived quantities — they
belong to the (job, candidate document, algorithm) triple, not to the job
row. Persisting them makes them stale the moment a resume or requirement
changes, invites divergence between stored and computed values, and couples
list queries to a column that can never be trusted.

Prior art surveyed (ATS/recruiting platforms and the matching literature):

- **Gupy (Gaia)** — ML/DL semantic similarity, weighted per-criterion
  adherence scored 0-100. We approximate the *weighted multi-signal* shape
  deterministically instead of with embeddings.
- **Sólides / Catho / InfoJobs** — literal keyword correspondence with
  recency-weighted experience. Our `keyword` mode is the deterministic
  analog: normalized exact + light-stemmed token coverage.
- **Greenhouse Talent Matching** — recruiter-calibrated weighted skills plus
  "related terms"; Strong/Good/Partial/Limited bands. Our per-requirement
  `{matched, weight, score}` breakdown mirrors the weighted-requirement view.
- **Workday Skills Cloud / HiredScore** — canonical skills ontology with
  required-skills weighting. We keep it honest: no external taxonomy, just
  the job's own requirement weights.
- **Oracle Taleo** — three selectable modes (Exact / Related / Conceptual).
  We expose three selectable algorithms for the same reason: different
  buyers want different strictness.
- **Lever** — field extraction + stemmed word forms, no abbreviations.
  Informs our light stemmer (trailing-`s` handling only — no aggressive
  suffix stripping that mangles tokens like `kubernetes`).
- **Ashby** — literal boolean full-text search. The strict end of `keyword`.
- **iCIMS / Jobvite** — keyword presence and frequency/density (TF-IDF
  flavored). Our `tfidf` mode is cosine similarity over TF-IDF vectors with
  IDF computed over the job's own section documents — a deterministic local
  corpus, no external document frequency table.
- **SmartRecruiters (Winston) / academic hybrid matchers** — multi-signal
  ensembles outperform single signals. Our `hybrid` mode is a fixed-weight
  ensemble (ADR 0038 rebalanced it to four components):
  `0.45·keyword + 0.20·tfidf + 0.15·skill_coverage + 0.20·phrases`.
- **Jobscan (grader)** — hard skills > job title > soft skills > keywords.
  Informs component weighting inside the ensemble.

## Decision

1. **Scores are computed at request time, never stored.** A pure-stdlib
   `domain/matching.py` exposes `score_match(job, resume_document,
   algorithm) -> MatchResult`. No clock, no randomness, no I/O, no
   persistence — identical inputs always produce identical output, including
   stable-sorted term lists. `services/matching.py` resolves the baseline
   and calls it; `infrastructure/` is untouched.
2. **Three selectable algorithms** (`MatchAlgorithm`):
   - `keyword` — alias/stem-normalized token coverage, weighted by
     requirement `weight`.
   - `tfidf` — cosine similarity over TF-IDF vectors; corpus = the job
     posting's own section documents (deterministic, no external corpus).
   - `hybrid` — fixed-weight ensemble of keyword + tfidf + skill coverage +
     phrases (ADR 0038); the default.
3. **Baseline resolution**: an application's tailored resume wins; otherwise
   the portfolio document for the requested `locale`; with no `locale`,
   every portfolio locale is scored and the highest score wins (ties →
   lexicographically first locale). `POST /api/match` scores arbitrary
   inline `{job, resume}` pairs with zero database access.
4. **API surface** (all Bearer-auth, same error envelope):
   - `GET /api/jobs/{id}/match?algorithm=&applicationId=&locale=`
   - `GET /api/applications/{id}/match?algorithm=&locale=`
   - `POST /api/match` — `{algorithm, job, resume}`
   Response: `score` (0-100), `algorithm`, `baseline`
   (`{kind, locale, applicationId}`), `components`, `matchedTerms`,
   `missingTerms`, `requirements[]` (`{text, weight, matched, score}`).
5. **`jobs.match_score` and its index/check constraint are dropped** by
   Alembic migration `0003_drop_match_score` (reversible). Along with the
   column go `matchScore` from job schemas, `minMatchScore` filtering,
   `match_score_asc|desc` sorting, and `avgMatchScore` stats — they were
   only meaningful against a trusted stored value, which no longer exists.
   Reintroducing score-based list filtering would require computing every
   row's score per request; that cost is deliberately not paid (YAGNI —
   the dashboard can sort client-side on `/match` results if needed).

## Consequences

- The never-stored invariant is now structural: there is no column to write
  to, so no code path can persist a score.
- Match results are reproducible and auditable — the breakdown
  (`components`, `matchedTerms`, `missingTerms`, `requirements`) explains
  every score.
- `GET /api/jobs` and `GET /api/jobs/stats` got cheaper and simpler.
- Scores depend on resume/portfolio content, so they change when documents
  change — correct behavior, since nothing is cached.
- Future scraper/ingestion work can populate `requirements` and let matching
  light up with no schema change.

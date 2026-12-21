---
hill: file-length
area: repo-wide (global LOC)
last-measured: 1e59182 — 2026-12-21
---

# File length / global lines of code

## Baseline

Two coupled measures:
- **Per-module cap:** pylint `too-many-lines` (`max-module-lines`,
  currently **400** in `pyproject.toml` — earlier notes saying 240 are
  stale) is a `verify_all.py` step, alongside design checkers
  (`too-many-branches`,
  `too-many-statements`, `arguments-differ`, `signature-differs`,
  `inconsistent-return-statements`, `unnecessary-pass`) — see ADR 0028
  for deferred thresholds.
- **Global LOC:** total non-generated Python lines across `src/`,
  `alembic/`, `tests/`, `scripts/` — the climbable metric.

## Fitness command

```bash
# global metric (exclude caches/generated):
git ls-files '*.py' | grep -v '__pycache__' | xargs wc -l | tail -1
# per-module hotspot view (context only):
find src alembic tests scripts -name '*.py' | xargs wc -l | sort -rn | head -20
```

## Target

**Tentatively reduce at every loop — GLOBALLY.** Each pass must attempt
one bounded change that reduces the GLOBAL count (dead-code removal,
shared-helper extraction, collapsing verbose-equivalent code) — never
per-file or per-directory gaming. Splitting a module does not reduce the
global count and does not count as an improvement by itself (though it
may be required to satisfy the line cap).

**Ratchet:** when the per-module cap is green, lower
`max-module-lines` one notch in the same loop
that verifies the split work — each ratchet forces the next oversized
modules to split cohesively. Never raise the cap to pass; never split
mechanically to dodge it.

## Integrity rules

- The `max-module-lines` cap and pylint checker list are reviewed gate
  config — only ever LOWER the cap (ratchet), never raise it or drop
  checkers to pass.
- Splits must follow domain/layer boundaries, not arbitrary chunks.
- Keep `black` formatting clean — reformatting churn inflates diffs
  without reducing real complexity.

## Environment

Local.

## Loop log

| Date | HEAD | Metric before→after | Change | Outcome |
| ---- | ---- | ------------------- | ------ | ------- |
| 2026-12-02 | 2a885a0 | module-length gate green | all modules within 250-ln cap; global LOC reduction deferred to next loop | passing |
| 2026-12-02 | 931090d | global LOC = 46,846 (`git ls-files '*.py'` wc -l) | measured only — session redirected to skill hardening + new hill registration before a reduction attempt; largest files: alembic 0004 (343), 0002 (318) are generated migrations (excluded from reduction targets) | passing |
| 2026-12-02 | 931090d+ | cap 250→240; global LOC 46,846→47,331 | ratcheted `max-module-lines` to 240 and split all 14 offenders cohesively (9 src + 5 test modules into `job_repository`, `job_requirements`, `ingestion_runs`, `job_classification_rules`, `matching_tfidf`, `application_documents`, `jobs_close`, `factory_apply`, `apply_proposals`, + 5 test splits); verify_all green | improved |
| 2026-12-21 | e3f1d1b | global LOC 74,814→74,724 | consolidated identical `_fact`/`_basics`/`_resolve` test helpers into `tests/unit/domain/apply_answers_fixtures.py` (ptbr + generic_form + answers modules); 32 tests green, ruff/black/mypy clean | improved |
| 2026-12-21 | c40400b | 74,724→74,625 | `_client_ctx` MockTransport helper deduped across 5 ATS spec files into `fetcher_fakes.client_ctx`; 355 infra tests green | improved |
| 2026-12-21 | c7ade02 | 74,625→74,602 | `_job_with_requirement` JobDraft builder shared via `matching_fixtures`; matching specs green | improved |
| 2026-12-21 | d845d68 | 74,602→74,587 | `RepoOverrides`+`repo()` GithubRepo builder shared via `github_helpers.py`; 39 tests green | improved |
| 2026-12-21 | 1e59182 | 74,587→74,570 | `GREENHOUSE_PAYLOAD`/`LEVER_PAYLOAD` shared via `board_payloads.py`; 25 tests green. Running total 74,814→74,570 = −244; ~25 small cross-suite payload clusters remain (~10-15 ln each) | improved |

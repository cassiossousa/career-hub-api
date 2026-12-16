# ADR 0046: Salary expectation benchmarking

## Status

Accepted — 2026-12.

## Context

Apply forms routinely ask for a salary expectation, and job postings
disclose salary ranges with growing frequency (pay-transparency laws,
structured ATS fields, BR "faixa salarial" labels). The tracker already
stores `salary_min`/`salary_max`/`currency` on jobs but had no way to
answer "what should I ask for this role?" The naive answer — average the
stored ranges — is wrong three ways: cadences differ (BRL monthly CLT vs
USD annual vs hourly contract), currencies differ, and a 3-sample "average"
is indistinguishable from a 300-sample one unless the sample size is
reported honestly.

## Decision

**`salary_period` on jobs.** `Job`, `JobDraft`/`JobPatch`, `JobResponse`,
`IngestedJob`, and `JobModel` carry `salary_period`
(`annual|monthly|hourly|unknown`, default `unknown`) via migration 0014.
Ingestion parsers emit it from structured fields (Greenhouse
`pay_input_ranges` behind `pay_transparency=true`, Lever `salaryRange`)
or text markers (`/yr`, `por mês`, `per hour`, …) via
`parse_salary_from_text`. Unknown stays unknown — never guessed.

**Pure domain + thin service.** `domain/salary_benchmark.py` holds all
statistics (peer scoping, percentiles, confidence tiers);
`domain/salary_norm.py` holds unit conversion (annualization
monthly×12 / hourly×2080, optional FX via `FxRateProvider`).
`SalaryBenchmarkService` orchestrates repositories only — mirroring
`services/matching` (runtime-computed, never persisted, ADR 0015
precedent).

**Endpoints.** `GET /api/jobs/{id}/salary-benchmark` and
`GET /api/applications/{id}/salary-benchmark`, Bearer auth, optional
`maxAgeDays`/`currency`/`period` query params. Response carries
`suggestedMin/Max/Mid`, `confidenceTier` (high ≥10, medium 4–9, low 1–3,
none = 0), per-source breakdown, and `stats: null` when the sample is
empty — zero fabricated numbers.

**Cross-currency/period comparison.** Candidates are normalized to a
target currency+period: period via annualization, currency via injected
FX rates (`infrastructure/fx_rates.py`); unconvertible peers are excluded
rather than approximated.

**Apply-fill priority.** `salary_expectation` resolves: explicit
`profile_facts` compensation fact → job's own disclosed range → benchmark
P50 midpoint (plain digits). Surfaced in `ApplyFillDeps` via
`SalaryBenchmarkService`; the frontend mirrors the same slot detection
for its one-click chip.

## Consequences

- Ingestion now emits salary cadence everywhere it emits salary; older
  rows stay `unknown` and are excluded from benchmarks (honest, not
  backfilled by guesswork).
- Percentile math is deterministic and unit-tested; FX rates are a
  provider seam so tests stay offline.
- `salaryPeriod` is additive on job payloads — old clients ignore it.

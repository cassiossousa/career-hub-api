---
hill: test-coverage
area: src/job_tracker_api
last-measured: 931090d — 2026-12-02
---

# Test strength & coverage

## Baseline

Gate: `pytest tests/unit tests/contract tests/integration
--cov=src/job_tracker_api --cov-branch --cov-fail-under=90` — branch
coverage floor 90% across ALL suites in one run (unit + contract +
Docker-backed integration; measuring without integration under-reports).
Per-file floors are not used — the single global floor is deliberate.

Mutation evidence rides along: `check_mutation_diff.py` (diff-scoped,
PR-sized) and core Stryker-equivalent mutmut runs for pure-logic modules —
see `mutation-testing` hill.

## Fitness command

```bash
uv run pytest tests/unit tests/contract tests/integration \
  --cov=src/job_tracker_api --cov-branch --cov-report=term-missing \
  --cov-fail-under=90 -q -p no:randomly
# fast loop: uv run python scripts/test_changed.py  (changed-files scope)
```

## Target

Hold ≥90% branch with growing margin; raise `--cov-fail-under` when
coverage improves (ratchet up only, never down). New modules ship with
tests in the same change.

## Integrity rules

- No tautological tests — assert behavior and state, never mock
  configuration (see `test-falsification` skill; mutmut is the arbiter).
- `-p no:randomly` stays in deterministic gates — order randomization is
  CI-only (`test-shuffle` job).
- Integration tests need Docker (testcontainers); a coverage number
  measured without them is not the gate number.
- Don't write tests purely to inflate coverage — cover branches that
  carry logic (guards, fallbacks, state transitions, error paths).

## Environment

Docker for the integration suite; otherwise local.

## Loop log

| Date | HEAD | Metric before→after | Change | Outcome |
| ---- | ---- | ------------------- | ------ | ------- |
| 2026-12-02 | 2a885a0 | 91.59% branch, 1051 tests | verify_all green; margin over 90% floor = 1.59% | passing |
| 2026-12-02 | 931090d | 91.59% branch, 1051 tests | verify_all step 12 green in 195.6s; margin unchanged at 1.59% | passing |
| 2026-12-02 | 931090d+ | 91.68% branch, 1059 tests | +8 tests (Remotive parser + split suites); margin over 90% floor = 1.68% | passing |

---
hill: mutation-testing
area: changed + pure-logic core
last-measured: 931090d — 2026-12-02
---

# Mutation testing (mutmut)

## Baseline

Two scopes (see `test-falsification` skill and `scripts/check_mutation_diff.py`):
- **Diff-scoped** — mutants in files changed vs the base ref; PR-sized,
  the routine gate.
- **Core** — pure-logic modules (`domain/`, deterministic services);
  expensive (minutes–hours), dedicated sessions only.

mutmut is POSIX-only — on Windows use WSL or CI; this is a documented
pressure valve, not a skipped gate.

## Fitness command

```bash
# diff-scoped (sanctioned path):
uv run python scripts/check_mutation_diff.py
# core (dedicated session, WSL/CI): mutmut run + mutmut results
```

## Target

Every surviving mutant is a test gap — strengthen the assertion that
should have caught it. Break-score floors live in the check scripts;
never exclude modules/functions or lower timeouts to pass.

## Integrity rules

- Equivalent mutants (provably unobservable mutations) may be excluded
  only with an inline comment in the mutmut config explaining why —
  never blanket-exclude modules.
- mutmut's exit code is not authoritative — read `mutmut results`
  survivor list before claiming green.
- A surviving mutant on changed business logic blocks the change —
  that's the point of the gate.

## Environment

WSL or CI on Windows (POSIX-only tool); otherwise local.

## Loop log

| Date | HEAD | Metric before→after | Change | Outcome |
| ---- | ---- | ------------------- | ------ | ------- |
| 2026-12-02 | 2a885a0 | not run | no business-logic diff this loop; mutmut needs WSL on Windows | deferred |
| 2026-12-02 | 931090d | not run | loop-2 diff is docs/registry-only (no Python business logic); mutmut still needs WSL on Windows | needs-env: wsl-required-for-mutmut |
| 2026-12-02 | 931090d+ | not run | loop-3 diff includes business-logic-adjacent changes (Remotive parser, repository/service splits) but mutmut still needs WSL on Windows | needs-env: wsl-required-for-mutmut |

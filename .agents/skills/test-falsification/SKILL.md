---
name: test-falsification
description: How to prove tests actually catch bugs via mutation testing (mutmut) and how to interpret results without gaming the gate.
---

# Test Falsification

- Mutation testing runs `mutmut` (POSIX-only; use WSL or CI on Windows) scoped to files changed vs `origin/main...HEAD` via `scripts/check_mutation_diff.py`.
- A surviving mutant means a test gap, not a tooling problem. Strengthen the assertion that should have caught it — do not delete the mutant, exclude the function, or lower the timeout to make the run pass.
- Equivalent mutants (mutations that cannot change observable behavior, e.g. `x or True` on an always-truthy value) may be excluded only with an inline comment explaining why, in the mutmut config — never blanket-exclude modules.
- mutmut's exit code is not authoritative: the gate inspects `mutmut results` output. Read the actual surviving-mutant list before claiming the gate passed.
- Unit/contract tests run under `pytest --cov=src/job_tracker_api --cov-branch --cov-fail-under=90`. Coverage is a floor, not a target — do not write tests purely to inflate it.

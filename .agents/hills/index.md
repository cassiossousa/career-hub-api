# Hills index — career-hub-api

One loop = measure → one bounded improvement → record, per hill. See
`README.md` for the file contract and integrity rules. Baselines are
established on first measurement — the gates themselves are the floors.

**Registry policy:** a hill earns its place only if it carries a metric
that can improve *beyond* what `verify_all.py` already enforces — and it
must actually be able to produce that improvement in practice (not
measure-only churn or permanently env-blocked loops). Pure pass/fail
mirrors of existing gates (architecture contracts, migration lint,
OpenAPI snapshot, security scanners, vulture, clone detection) were
removed 2026-12-02 — they are gates, not hills. What remains:
global LOC + module cap, product-source coverage, and portfolio quality.

| Hill                | Area                              | Fitness (summary)                                   | Metric vs target                 | Status     | Last loop |
| ------------------- | --------------------------------- | --------------------------------------------------- | -------------------------------- | ---------- | --------- |
| `file-length`       | repo-wide (global LOC)            | global non-generated line count + pylint cap       | cap ratchets down; global LOC reduced | passing  | 2026-12-21  |
| `ingestion-sources` | `infrastructure/ingestion_*`      | scout → ONE change: unblock buggy parser > new source > targeting | +1 working source per loop | passing  | 2026-12-21  |
| `portfolio-quality` | portfolio + profile-facts data    | gap diff → ONE truthful improvement per loop (needs prod API)      | ≥1 tailored resume first, then climb | open       | 2026-12-21  |

Removed 2026-12-21 (registry prune — hills that only re-measured noise,
mirrored a gate-enforced metric, or could never run in this
environment; evidence in `loops/2026-12-21-registry-prune.md`):

- `test-coverage` — the 90% branch floor is a `verify_all.py` gate;
  loops only re-measured the margin (91.59→91.68%). Coverage work
  continues under the gate and `test_changed.py`, not the hill.
- `gate-times` — three loops, all `measured`, zero optimizations ever
  attempted; per-step timing already prints in `verify_all.py` output.
- `mutation-testing` — three loops, all `needs-env`/`deferred`: mutmut
  is POSIX-only and never ran on this Windows host. The diff-scoped
  check (`check_mutation_diff.py`) remains a `verify_all.py` gate.

Status legend: `failing` = a gate is red now; `open` = climbable, not gated;
`passing` = gate green; `at-ceiling` = metric already optimal (standing
rules may still require action — see each hill file); `needs-env` =
prerequisites missing in this environment.

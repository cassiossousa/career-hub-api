# Hills index — job-tracker-api

One loop = measure → one bounded improvement → record, per hill. See
`README.md` for the file contract and integrity rules. Baselines are
established on first measurement — the gates themselves are the floors.

**Registry policy:** a hill earns its place only if it carries a metric
that can improve *beyond* what `verify_all.py` already enforces. Pure
pass/fail mirrors of existing gates (architecture contracts, migration
lint, OpenAPI snapshot, security scanners, vulture, clone detection)
were removed 2026-12-02 — they are gates, not hills. What remains:
coverage margin, gate times, global LOC + module cap, mutation
break-score, and product-source coverage.

| Hill                    | Area                              | Fitness (summary)                                   | Metric vs target                 | Status   | Last loop |
| ----------------------- | --------------------------------- | --------------------------------------------------- | -------------------------------- | -------- | --------- |
| `test-coverage`         | `src/job_tracker_api`             | `pytest --cov-branch --cov-fail-under=90` (all suites) | branch ≥90%, raise as it improves | passing  | 2026-12-02  |
| `gate-times`            | `scripts/verify_all.py` + hooks   | per-step timing of verify_all / verify_pre_push     | decreased every loop             | measured | 2026-12-02  |
| `file-length`           | repo-wide (global LOC)            | global non-generated line count + pylint cap       | cap ratchets down; global LOC reduced | passing  | 2026-12-02  |
| `mutation-testing`      | changed/core business logic       | `check_mutation_diff.py` / mutmut                    | break-score floors held          | deferred | 2026-12-02  |
| `ingestion-sources`     | `infrastructure/ingestion_*`      | scout → ONE change: unblock buggy parser > new source > targeting | +1 working source per loop | passing  | 2026-12-02  |
| `portfolio-quality`     | portfolio + profile-facts data    | gap diff → ONE truthful improvement per loop (needs prod API)      | ≥1 tailored resume first, then climb | registered | 2026-12-02  |

† mutmut is POSIX-only — on Windows it needs WSL or CI (`check_mutation_diff.py`
is the sanctioned path; core runs are dedicated-session work).

Status legend: `failing` = a gate is red now; `open` = climbable, not gated;
`passing` = gate green; `at-ceiling` = metric already optimal (standing
rules may still require action — see each hill file); `needs-env` =
prerequisites missing in this environment.

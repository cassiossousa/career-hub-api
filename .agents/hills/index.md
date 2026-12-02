# Hills index — job-tracker-api

One loop = measure → one bounded improvement → record, per hill. See
`README.md` for the file contract and integrity rules. Baselines are
established on first measurement — the gates themselves are the floors.

| Hill                    | Area                              | Fitness (summary)                                   | Metric vs target                 | Status   | Last loop |
| ----------------------- | --------------------------------- | --------------------------------------------------- | -------------------------------- | -------- | --------- |
| `test-coverage`         | `src/job_tracker_api`             | `pytest --cov-branch --cov-fail-under=90` (all suites) | branch ≥90%, raise as it improves | passing  | 2026-12-02  |
| `gate-times`            | `scripts/verify_all.py` + hooks   | per-step timing of verify_all / verify_pre_push     | decreased every loop             | measured | 2026-12-02  |
| `dead-code`             | repo-wide                         | `uv run python scripts/check_dead_code.py` (vulture)| always zero                      | at-ceiling | 2026-12-02 |
| `file-length`           | repo-wide (global LOC)            | global non-generated line count + pylint cap       | reduced globally each loop       | passing  | 2026-12-02  |
| `clones`                | `src`, `scripts`                  | `pylint --enable=duplicate-code`                    | 0 duplicates                     | at-ceiling | 2026-12-02 |
| `mutation-testing`      | changed/core business logic       | `check_mutation_diff.py` / mutmut                    | break-score floors held          | deferred | 2026-12-02  |
| `architecture`          | layer boundaries                  | `lint-imports` + `check_architecture.py` + case check | 0 violations                  | passing  | 2026-12-02  |
| `migration-policy`      | `alembic/`                        | `check_migrations.py` + `check_single_migration.py` | ≤1 pending revision, lint clean  | passing  | 2026-12-02  |
| `openapi-contract`      | `openapi.json` ↔ career-hub      | `export_openapi.py --check` + client sync           | snapshot fresh, clients in sync  | passing  | 2026-12-02  |
| `security-scanners`     | `src`, `scripts`, deps            | bandit + pip-audit + semgrep + deptry               | 0 findings                       | passing  | 2026-12-02  |

† mutmut is POSIX-only — on Windows it needs WSL or CI (`check_mutation_diff.py`
is the sanctioned path; core runs are dedicated-session work).

Status legend: `failing` = a gate is red now; `open` = climbable, not gated;
`passing` = gate green; `at-ceiling` = metric already optimal (standing
rules may still require action — see each hill file); `needs-env` =
prerequisites missing in this environment.

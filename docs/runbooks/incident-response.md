# Incident Response Runbook — job-tracker-api

Scope: the FastAPI + SQLAlchemy + PostgreSQL messages API (Render deploy,
Docker Compose for local/staging). Keep this file executable: every step is a
command or a decision, not prose.

## 1. Triage (first 5 minutes)

| Symptom | Check | Meaning |
|---|---|---|
| 5xx spike / alerts | `curl -s https://<host>/api/health` vs `/api/readyz` | `health`=ok + `readyz`=503 → **database unreachable**; both fail → **app down** |
| Slow requests | structlog JSON logs: filter `request_id`, `path`, `duration` | correlate with `x-request-id` response header |
| DB saturation | Render Postgres metrics / `pg_stat_statements` | see §4 |

Logs are structured JSON (structlog) with `request_id`, `trace_id` (when OTLP
is configured), `path`, `status`, `duration_ms`. Query by `request_id` to
reconstruct one request end-to-end.

## 2. Database unreachable (readyz 503)

1. Check Render DB status (dashboard → database → metrics). Free-plan Postgres
   suspends on inactivity — cold-start latency is expected, sustained 503 is not.
2. Check `DATABASE_URL` secret is set (`sync: false` in `render.yaml`).
3. Check pool exhaustion: `SELECT count(*) FROM pg_stat_activity;` — the engine
   caps at `DB_POOL_SIZE + DB_MAX_OVERFLOW` connections; `pool_pre_ping` recycles
   dead ones.
4. Statement timeouts are enforced server-side (`statement_timeout=5s`,
   `idle_in_transaction_session_timeout=10s`). A runaway query dies in 5s, not
   forever — if clients still see 500s, the query itself is the bug; capture it
   via `pg_stat_statements` (§4) and open an issue.

## 3. App down / crash loop

1. `render logs` (or `docker compose logs api` locally) — look for the last
   exception before exit. Startup is fail-closed: missing/invalid env vars stop
   the process immediately (pydantic-settings).
2. Recent deploy? Roll back: Render dashboard → deploys → "Rollback" (previous
   image), or `git revert <sha>` + push. `preDeployCommand` runs
   `alembic upgrade head` — a rollback to code older than the current schema
   head can break; check `alembic current` vs `alembic heads` first.
3. Worker recycling is enabled (`UVICORN_MAX_REQUESTS=1000` + jitter). If
   memory grows steadily *within* one worker's lifetime, that's a leak — capture
   a heap profile (`py-spy`/`memray`, see §6) before restarting.

## 4. Query performance forensics

Compose Postgres enables `pg_stat_statements` + `auto_explain` (plans logged at
≥500 ms). In production (Render), enable the extensions once per database:

```sql
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;
```

Then:

```sql
-- Top queries by total time
SELECT calls, mean_exec_time, query
FROM pg_stat_statements ORDER BY total_exec_time DESC LIMIT 10;

-- Currently running / blocked
SELECT pid, state, wait_event, now() - query_start AS age, left(query, 120)
FROM pg_stat_activity WHERE state <> 'idle' ORDER BY age DESC;
```

`auto_explain` output appears in Postgres logs for slow statements — look for
sequential scans on `messages` (only expected at small table sizes).

## 5. Deploy / migration incidents

- Migrations are forward-only and linted (`scripts/check_migrations.py`): no
  non-nullable `add_column` without `server_default`, no `drop_*`, no type
  changes, no non-concurrent indexes.
- Before ANY manual schema change: `scripts/schema_diff.py` (migra) to diff
  live vs migrated schema; `alembic check` must stay clean.
- Restore drill (run quarterly or after backup-script changes):
  `uv run python scripts/audit_deep.py` — includes the pg_dump → wipe →
  pg_restore → API-verify drill automatically.
- Manual restore: `uv run python scripts/restore_prod_db.py --dump <file>`
  (validates the dump with `pg_restore --list` first).

## 6. Manual tools (not CI gates)

| Tool | Command | Purpose |
|---|---|---|
| Chaos latency | `uv run python scripts/chaos_db.py --latency-ms 250 --duration-s 60` | Inject latency into API↔Postgres via toxiproxy; verify statement_timeout fires instead of hangs |
| pgbench smoke | `uv run python scripts/pgbench_smoke.py` | Connection/lock saturation sanity vs compose Postgres |
| Schema diff | `uv run python scripts/schema_diff.py` | migra diff: alembic-head schema vs live DB |
| Mutation gate | `uv run python scripts/check_mutation_diff.py` | mutmut on changed files (WSL/Linux/CI) |
| Load smoke | `uv run locust -f tests/load/locustfile.py --host http://127.0.0.1:8000 --users 20 --spawn-rate 5 --run-time 90s --headless` | Burst-traffic sanity |

## 7. Escalation criteria

Page/escalate when: readyz 503 persists >5 min, error rate >1% for >10 min,
DB connections at pool ceiling for >15 min, or any suspected data corruption
→ stop writes (`render.yaml` scale to 0 or maintenance), snapshot DB, then
investigate. Never run `DROP`/manual DDL against production outside a
migration revision.

---
hill: migration-policy
area: alembic/
last-measured: pending — first loop establishes
---

# Migration policy

## Baseline

Two gates: `scripts/check_migrations.py` (Alembic revision lint —
revision graph sanity, docstring/metadata conventions) and
`scripts/check_single_migration.py` (at most ONE Alembic revision pending
vs `origin/main` — committed, staged, unstaged, or untracked; ADR 0014).
`check_migration_drift.py` / `check_migration_roundtrip.py` exist for
deeper audit_deep checks.

## Fitness command

```bash
uv run python scripts/check_migrations.py
uv run python scripts/check_single_migration.py
```

## Target

0 violations: lint-clean revisions and ≤1 pending migration vs
`origin/main` at all times. Land the pending migration before authoring
the next — instant-rejection rule.

## Integrity rules

- DDL lives ONLY in `alembic/versions/` — never bootstrap schema at
  startup, never `schema.sql`-style execution.
- Never merge/rebase two pending migrations into one file to satisfy the
  gate — land them sequentially.
- Migration content changes after landing require a NEW revision, not an
  edit to history (production DBs already ran it).
- See `migration-safety` skill for deploy ordering and backup/restore
  before touching anything destructive.

## Environment

Local (drift/roundtrip checks may need the compose DB — Docker available).

## Loop log

| Date | HEAD | Metric before→after | Change | Outcome |
| ---- | ---- | ------------------- | ------ | ------- |
| 2026-12-02 | 2a885a0 | 0 pending revisions, lint clean | verify_all steps 7-8 green | passing |

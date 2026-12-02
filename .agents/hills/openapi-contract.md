---
hill: openapi-contract
area: openapi.json ↔ career-hub clients
last-measured: pending — first loop establishes
---

# OpenAPI contract freshness

## Baseline

`openapi.json` is the committed contract snapshot;
`scripts/export_openapi.py --check` verifies it matches the live app.
Downstream, `career-hub/apps/job-tracker` consumes it via
`contract/openapi.json` + generated `src/services/api/generated/
openapi.ts` + `src/services/types/*` re-exports — drift surfaces as
`tsc` errors there (`check:api-contract --workspace job-tracker`).
Portfolio reads hand-typed public endpoints.

## Fitness command

```bash
uv run python scripts/export_openapi.py --check
# downstream freshness (from career-hub root):
npm run check:api-contract --workspace job-tracker
```

## Target

Snapshot always fresh after any API-surface change; career-hub generated
client synced in the same logical change (multi-part-change sequencing:
backend → openapi.json → `sync:api-contract` → frontend).

## Integrity rules

- NEVER hand-edit `openapi.json` or career-hub's `generated/openapi.ts` —
  regenerate via `export_openapi.py` / `sync:api-contract`.
- Contract changes are breaking-change aware: the frozen contract list in
  AGENTS.md §3 + ADR 0007 governs additions/removals; renaming/removing
  fields needs an ADR and a migration path for clients.
- Error envelope, auth, pagination bounds, camelCase aliases, and
  `extra="forbid"` request bodies are contract invariants — changing them
  is an API change, not a hill-climb tweak.

## Environment

Local; career-hub sibling checkout for the downstream check.

## Loop log

| Date | HEAD | Metric before→after | Change | Outcome |
| ---- | ---- | ------------------- | ------ | ------- |
| 2026-12-02 | 2a885a0 | openapi.json up to date | verify_all step 17 green; client sync unchanged | passing |

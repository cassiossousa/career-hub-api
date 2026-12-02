---
hill: security-scanners
area: src/, scripts/, dependencies
last-measured: pending — first loop establishes
---

# Security scanners

## Baseline

Four scanners in `verify_all.py`: `bandit -r src -ll` (Python SAST),
`pip-audit` (dependency CVEs against `uv.lock`), `semgrep scan --config
.semgrep.yml --error` via `uvx` (ephemeral env — keeps Semgrep's
vulnerable transitive deps out of the audited lockfile, ADR 0009), and
`deptry src alembic tests` (dependency usage hygiene).

## Fitness command

```bash
uv run bandit -r src -ll -q
uv run pip-audit
uv run deptry src alembic tests
uvx --from semgrep semgrep scan --config .semgrep.yml --error src scripts tests alembic
```

## Target

0 findings across all four. New findings are fixed in code or deps —
never suppressed without a documented, reviewed exception.

## Integrity rules

- `API_KEY` is a required `SecretStr` ≥32 chars — fail closed; never
  commit `.env` or defaults (`.env.example` = names/placeholders only).
- The browser-embedded-key caveat (AGENTS.md §3) is documented interim
  posture — don't "fix" it by weakening auth or logging secrets.
- semgrep MUST stay on `uvx` — moving it into project deps reintroduces
  the CVE-poisoned transitive deps ADR 0009 removed.
- `# nosec`/`# nosemgrep`/bandit skips require inline justification and
  are reviewed like gate changes.
- Dependency additions need explicit approval (AGENTS.md §2) —
  `uv.lock` is the committed lockfile.

## Environment

Local; `uvx` downloads Semgrep's ephemeral env on first run (slow once,
cached after).

## Loop log

| Date | HEAD | Metric before→after | Change | Outcome |
| ---- | ---- | ------------------- | ------ | ------- |
| 2026-12-02 | 2a885a0 | 0 findings | semgrep 0 blocking, bandit clean, pip-audit clean, deptry clean | passing |

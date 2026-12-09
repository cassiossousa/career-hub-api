# Agent context — job-tracker-api

FastAPI + SQLAlchemy 2 + PostgreSQL backend for a personal job-application tracker: job postings + match scoring, applications pipeline, tailored resumes/portfolio documents, skills catalog, ingestion pipeline, and automated-apply runs. The frontend lives in the sibling repo `career-hub` (`apps/job-tracker` consumes this API; `apps/professional-portfolio` reads the public portfolio endpoints). This index is auto-injected into agent sessions; freshness is tracked per file via the `last-reviewed` frontmatter SHA.

## Area files

| File | Area | What it covers |
| ---- | ---- | -------------- |
| `platform.md` | `src/job_tracker_api/{infrastructure,api,main}.py`, `alembic/`, `scripts/` | Settings/config, engine/session, Alembic discipline, deploy topology (Render/Compose), verify_all/audit_deep gates, ADR index (`adr-index.md`) |
| `jobs-and-matching.md` | jobs + matching domain/services/routes | Jobs CRUD/filters/dedup/stats, filter presets, runtime match scoring (keyword/tfidf/hybrid, never stored), applications CSV/JSON export |
| `applications.md` | applications pipeline | Status pipeline + events timeline, interviews + calendar.ics, contacts, offers, cover letters, follow-ups, tags, recruiter touchpoints log |
| `documents.md` | resumes + portfolio | Per-application JSON resume docs (single-locale, frozen after `saved`), standalone resumes view, portfolio singleton documents, public languages endpoint |
| `skills.md` | skills catalog | Skill → skill-group catalog (open slug groups, user-managed), per-locale labels, group labels, resume/skills derivation with evidence |
| `automation.md` | ingestion + apply workers | Ingestion runs/fetchers/worker, apply runs state machine, ATS adapters, LLM answer drafts, profile facts, manual-submit invariant |

## Protocol

- Before editing an area, read its file here — it captures product purpose, architecture, invariants, and pitfalls that the AGENTS.md rules don't.
- After meaningful changes, run `/api-context-scout` (scout subagent, `.agents/agents/SCOUT.md`) or let the stop-hook nudge handle it. The scout may only write under `.agents/context/`.
- These files orient; they never replace `AGENTS.md` rules, `.agents/skills/`, or the ADRs (`NNNN-*.md`, indexed by `adr-index.md`). No secrets or env values belong here.
- `.agents/hills/` is the agent-maintained metrics registry (climbable hills, baselines, loop logs) — a companion to this store, NOT scout-owned; the `hill-climb` skill writes it.
- The `NNNN-*.md` files in this directory are the architecture decision records (formerly `docs/adr/`). They are authored with the change that makes the decision — the scout maintains only the named area files (`platform.md`, `jobs-and-matching.md`, etc.) and must not rewrite ADR bodies.

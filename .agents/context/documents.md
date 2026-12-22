---
area: documents
paths: src/job_tracker_api/api/routes/resumes.py src/job_tracker_api/api/routes/portfolio.py src/job_tracker_api/api/routes/github.py src/job_tracker_api/api/routes/cover_letters.py src/job_tracker_api/api/routes/resume_tailoring.py src/job_tracker_api/domain/resumes.py src/job_tracker_api/domain/resume_entries.py src/job_tracker_api/domain/resume_schema.py src/job_tracker_api/domain/resume_tailoring.py src/job_tracker_api/domain/portfolio*.py src/job_tracker_api/domain/github_projects.py src/job_tracker_api/domain/job_documents.py src/job_tracker_api/services/resumes.py src/job_tracker_api/services/portfolio.py src/job_tracker_api/services/github_projects.py src/job_tracker_api/services/github_readme.py src/job_tracker_api/services/cover_letters.py src/job_tracker_api/services/resume_tailoring*.py
last-reviewed: b117ec7179a02cf9e903fedc1c16d983d6efee36
---

# Resumes, portfolio, cover letters

## Product purpose

The candidate-side documents: per-application tailored resumes (JSON documents, never Markdown), standalone resume views, the portfolio singleton that feeds the public site, and per-application cover letters. These documents are also the baseline for match scoring (see jobs-and-matching.md).

## Per-application resumes (`/api/applications/{id}/resume`, `/api/resumes`)

- Document is **JSON with a top-level `locale` field — single-locale, never Markdown** (ADR 0012). `domain/resume_entries.py` models the structured entries.
- `skill_groups[].category` is an **open slug string** (any `[a-z0-9-]` slug via `clean_skill_group_name`), not the old closed `SkillCategory` enum — see skills.md for the user-managed `skill_groups` catalog. Stored documents with the six legacy slugs remain valid.
- Documents carry a `schema_version` key (`domain/resume_schema.py`, ADR 0035): shape is versioned in git, never content. `ResumeContent.from_dict` self-migrates older payloads forward on read; `scripts/migrate_resume_schema.py [--dry-run]` rewrites stored rows so payloads carry the key explicitly. Documents declaring a version NEWER than supported are rejected.
- **Editable only while the application is `saved`** (or before the resume exists); once the application leaves `saved` the resume is frozen — PUT → 409 `resume_locked`. `submittedAt` is stamped write-once when the application is submitted.
- `/api/resumes` is a standalone view of the same documents: `GET` list, `GET|PUT /{id}`, `POST` takes `applicationId` + document (409 if one exists).
- `GET /api/applications/{id}/resume/skills` derives the grouped Technical Skills section — see skills.md.

## Resume tailoring (`/api/applications/{id}/tailoring`, `/resume/tailor`)

- `GET .../tailoring` returns deterministic suggestions derived from the runtime match score — always works, no LLM needed. `POST .../resume/tailor` is a **dry run**: optional LLM rewrite (`services/resume_tailoring_llm.py`, gated by `llm_resume_tailoring_enabled` + shared monthly token budget) passed through fabrication guards (`domain/resume_tailoring.py` `validate_tailored_resume`/`guard_report`).
- **Nothing is persisted** — the human reviews the preview and saves via the existing `PUT /resume`, keeping the lock rule and schema versioning. Audit: attempts append `resume_tailoring` application events (counts toward the same `llm_tokens_since` budget as `apply_llm_draft`). Runbook: `docs/runbooks/job-hunt-pipeline.md`.

## Freeze status (2026-12 reorientation)

Resume tailoring (`/tailoring`, `/resume/tailor`) is frozen — deterministic suggestions and the LLM dry-run stay functional, no new work unless reopened. Portfolio documents and the public endpoints remain active (they feed the real portfolio site and the match baseline).

## Portfolio (`/api/portfolio`)

- Singleton JSONB holding `documents` (one content doc per locale) + shared `filters`. `GET|PUT /api/portfolio`; PUT body is `{locale, ...content, filters?}` — merges that locale's document; absent `filters` preserves stored rules.
- Documents may carry `languages`: canonical `language` enum + free-text `proficiency` + per-locale `labels` overrides (`domain/portfolio_languages.py`).
- Each locale document may also carry an optional `summary` (bounded `TEXT_MAX_LENGTH`, default `""`, cleaned like other text; old payloads without it still load). Because PUT replaces that locale's content document, omitting `summary` stores `""` rather than preserving a prior value. It feeds match scoring as candidate text for portfolio baselines — see jobs-and-matching.md.
- Each locale document may also carry an optional `summary_skills` list (camelCase `summarySkills` on the wire): free-text skill slugs bounded by `MAX_ITEMS_PER_GROUP` count and `ITEM_MAX_LENGTH` per item, cleaned via `_clean_items`/`_as_str_list` like other portfolio collections; absent in old payloads → `()`. Additive, backward-compatible; `openapi.json` regenerated and domain roundtrip/bounds test added. Stored only for now — nothing downstream (match scoring, derived skill groups) consumes it yet.
- `ProjectEntry` still stores `category`, `topics`, `featured`, `stars` so existing payloads round-trip, but the job-tracker project editor no longer exposes them and match scoring ignores them (`matching_extract.py`, acf30f9) — treat them as inert legacy fields, not editable content.
- `GET /api/portfolio/languages?locale=` is **PUBLIC (no auth)** — display-resolved union of languages across documents for the public portfolio site; `200 {languages: []}` when empty (ADR 0026).
- `GET /api/portfolio/site` is **PUBLIC** — all locale documents shaped for the portfolio SPA: `PortfolioContent` minus `projects` (GitHub is their source of truth — see below) and `filters`, with `languages` display-resolved per document locale (ADR 0040).
- `GET /api/github/projects` is **PUBLIC** — the portfolio's project feed sourced live from GitHub: featured/resume-topic repos → README fetch → frontmatter > section extraction > repo-metadata fallbacks (ADR 0041). `domain/github_projects.py` holds the wire types + `GithubApiError`; `infrastructure/github.py` is the REST client; `services/github_readme.py` parses README frontmatter/sections (PyYAML); `services/github_projects.py` caches per username with a TTL (`github_projects_cache_ttl_seconds`, default 1800) and serves the last-good payload when upstream fails. When `GITHUB_USERNAME` is unset, the endpoint returns 503 `service_unavailable` (GithubProjectsNotConfiguredError) rather than silently returning an empty list — 502 `upstream_unavailable` remains reserved for cold-cache GitHub outages.
- `domain/portfolio_filters.py` holds the shared filter rules that ingestion re-evaluates against (`evaluate_filter_result`).
- Leaf-type splits for the module-size gate: `ExperienceBullet`/`ExperienceEntry` live in `portfolio_experience.py` (split from `portfolio_content.py`); `ProjectEntry` lives in `portfolio_projects.py` (split from `portfolio.py`). `domain/portfolio.py` still re-exports all of them, but new leaf imports should use the leaf modules directly.

## Cover letters

- Covered in applications.md: one plain-text single-locale letter per application, PUT upserts, editable for the application's whole life (ADR 0020 — deliberately no lock).

## Pitfalls

- Locale handling is pervasive: documents are keyed by `locale`, labels fall back per-locale. Check `clean_locale` in `domain/validation.py` before adding locale-accepting endpoints.
- Portfolio PUT is a merge, not a replace — partial documents must not wipe other locales' content or stored `filters`.

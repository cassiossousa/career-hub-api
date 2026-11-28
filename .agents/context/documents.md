---
area: documents
paths: src/job_tracker_api/api/routes/resumes.py src/job_tracker_api/api/routes/portfolio.py src/job_tracker_api/api/routes/cover_letters.py src/job_tracker_api/domain/resumes.py src/job_tracker_api/domain/resume_entries.py src/job_tracker_api/domain/portfolio*.py src/job_tracker_api/domain/job_documents.py src/job_tracker_api/services/resumes.py src/job_tracker_api/services/portfolio.py src/job_tracker_api/services/cover_letters.py
last-reviewed: d9da0a42faa8d6656f3f20c29d57094fe4f31d90
---

# Resumes, portfolio, cover letters

## Product purpose

The candidate-side documents: per-application tailored resumes (JSON documents, never Markdown), standalone resume views, the portfolio singleton that feeds the public site, and per-application cover letters. These documents are also the baseline for match scoring (see jobs-and-matching.md).

## Per-application resumes (`/api/applications/{id}/resume`, `/api/resumes`)

- Document is **JSON with a top-level `locale` field — single-locale, never Markdown** (ADR 0012). `domain/resume_entries.py` models the structured entries.
- **Editable only while the application is `saved`** (or before the resume exists); once the application leaves `saved` the resume is frozen — PUT → 409 `resume_locked`. `submittedAt` is stamped write-once when the application is submitted.
- `/api/resumes` is a standalone view of the same documents: `GET` list, `GET|PUT /{id}`, `POST` takes `applicationId` + document (409 if one exists).
- `GET /api/applications/{id}/resume/skills` derives the grouped Technical Skills section — see skills.md.

## Portfolio (`/api/portfolio`)

- Singleton JSONB holding `documents` (one content doc per locale) + shared `filters`. `GET|PUT /api/portfolio`; PUT body is `{locale, ...content, filters?}` — merges that locale's document; absent `filters` preserves stored rules.
- Documents may carry `languages`: canonical `language` enum + free-text `proficiency` + per-locale `labels` overrides (`domain/portfolio_languages.py`).
- `GET /api/portfolio/languages?locale=` is **PUBLIC (no auth)** — display-resolved union of languages across documents for the public portfolio site; `200 {languages: []}` when empty (ADR 0026).
- `domain/portfolio_filters.py` holds the shared filter rules that ingestion re-evaluates against (`evaluate_filter_result`).

## Cover letters

- Covered in applications.md: one plain-text single-locale letter per application, PUT upserts, editable for the application's whole life (ADR 0020 — deliberately no lock).

## Pitfalls

- Locale handling is pervasive: documents are keyed by `locale`, labels fall back per-locale. Check `clean_locale` in `domain/validation.py` before adding locale-accepting endpoints.
- Portfolio PUT is a merge, not a replace — partial documents must not wipe other locales' content or stored `filters`.

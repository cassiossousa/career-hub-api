---
area: skills
paths: src/job_tracker_api/api/routes/skills.py src/job_tracker_api/domain/skills.py src/job_tracker_api/domain/portfolio_content.py src/job_tracker_api/services/skills.py src/job_tracker_api/infrastructure/repositories/skills.py
last-reviewed: 05d0851f39dc021ee053f9dd2a176f036ac48722
---

# Skills catalog

## Product purpose

A canonical catalog mapping base technical skills (e.g. `react`) to career-hub `SkillCategory` groups, with per-locale display labels — plus a derivation endpoint that turns a resume's skill evidence into a grouped Technical Skills section.

## Catalog (`/api/skills`)

- `GET|POST /api/skills`, `GET|PATCH|DELETE /api/skills/{id}`; Bearer auth.
- `?group=` filter; duplicate normalized name → 409.
- Each skill carries a `labels` JSONB map (locale → display label); absent locale falls back to `name`. Settable on create, replaceable via PATCH `labels`.
- The six `SkillCategory` groups live in `domain/portfolio_content.py`: `frontend`, `backend`, `databases`, `distributed`, `cloud`, `testing` — adding a category touches the enum AND label surfaces.

## Group labels (`/api/skill-group-labels[/{group}]`)

- Per-locale labels for the six `SkillCategory` groups; PUT replaces the whole map.

## Resume skills derivation (`GET /api/applications/{id}/resume/skills`)

- Derives the grouped Technical Skills section from the application's resume document: skill tags on experience bullets and project `technologies` resolve through the catalog into `groups → items → evidence` (each item keeps the backing bullet/project as evidence).
- Tags that don't match a catalog skill return under `unmatched` — honest, not dropped. See `domain/skills.py` (`DerivedSkill`, `SkillEvidenceSource`) and `services/skills.py`.

## Pitfalls

- Normalization: duplicate detection is on normalized names — check `clean_*` helpers before assuming case/format sensitivity.
- Evidence derivation depends on resume document shape (ADR 0012 single-locale JSON) — changes to `resume_entries.py` can silently empty the derived section; check `tests/unit` for skills coverage when editing resume structure.

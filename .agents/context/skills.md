---
area: skills
paths: src/job_tracker_api/api/routes/skills.py src/job_tracker_api/domain/skills.py src/job_tracker_api/domain/portfolio_content.py src/job_tracker_api/services/skills.py src/job_tracker_api/infrastructure/repositories/skills.py
last-reviewed: f0eed20fcd1cb6fdf3fac61d5a88d957bcf6f5c5
---

# Skills catalog

## Product purpose

A canonical catalog mapping base technical skills (e.g. `react`) to user-managed skill-group slugs (e.g. `frontend`), with per-locale display labels — plus a derivation endpoint that turns a resume's skill evidence into a grouped Technical Skills section.

## Catalog (`/api/skills`)

- `GET|POST /api/skills`, `GET|PATCH|DELETE /api/skills/{id}`; Bearer auth.
- `?group=` filter; duplicate normalized name → 409.
- Each skill carries a `labels` JSONB map (locale → display label); absent locale falls back to `name`. Settable on create, replaceable via PATCH `labels`.

## Skill groups (`/api/skill-groups`) — NEW, uncommitted

- **In-progress refactor (working tree, uncommitted):** the closed `SkillCategory` StrEnum was replaced by open slug-based group names. `domain/portfolio_content.py` now exports `clean_skill_group_name` + `SKILL_GROUP_NAME_PATTERN`/`SKILL_GROUP_NAME_MAX_LENGTH` (lowercase `[a-z0-9-]` slugs); `SkillGroup.category`, `TechnicalSkill.group`, `SkillDraft/Patch.group`, and `SkillGroupLabels.group` are all plain `str`. `domain/portfolio.py` re-exports the helpers and dropped `SkillCategory`.
- New `skill_groups` table (`SkillGroupModel`: slug `name` PK-referenced, `position` ordering) — migration `alembic/versions/0011_skill_groups.py` (untracked) seeds the six legacy groups in enum order and makes `technical_skills.group` an FK (`ON UPDATE CASCADE`, `ON DELETE RESTRICT`) and `skill_group_labels.group` an FK (`CASCADE` both ways).
- New routes: `GET|POST /api/skill-groups`, `PATCH|DELETE /api/skill-groups/{group}` (`SkillGroupSummary` = name + position + skill_count). Rename cascades to skills/labels via FK; delete of a group that still owns skills → 409 (`SkillGroupInUseError`). `POST /api/skills`/`PATCH` now 422/400 on unknown group via `SkillService._require_group`.
- Group-label endpoints (`/api/skill-group-labels[/{group}]`) now take any slug path param and 404 on unknown group; `list_group_labels` returns one entry per persisted group (not per enum member).
- `derive_skill_groups` gained a `group_positions` param — derived groups sort by catalog `position` (unknown groups last, by name) instead of enum order.
- **Incomplete state:** `tests/unit/services/test_skills.py` and `tests/unit/domain/test_portfolio.py` still reference the removed `SkillCategory` (broken); `openapi.json` snapshot still contains `SkillCategory`/old routes; ADR `0021-technical-skills.md` not yet amended (still describes the enum). Do not treat this as landed.

## Resume skills derivation (`GET /api/applications/{id}/resume/skills`)

- Derives the grouped Technical Skills section from the application's resume document: skill tags on experience bullets and project `technologies` resolve through the catalog into `groups → items → evidence` (each item keeps the backing bullet/project as evidence).
- Tags that don't match a catalog skill return under `unmatched` — honest, not dropped. See `domain/skills.py` (`DerivedSkill`, `SkillEvidenceSource`) and `services/skills.py`.

## Pitfalls

- Normalization: duplicate detection is on normalized names — check `clean_*` helpers before assuming case/format sensitivity. Group names are validated by `clean_skill_group_name` (slug pattern), but referential integrity (group must exist) is enforced in `SkillService`, not the domain validators.
- Evidence derivation depends on resume document shape (ADR 0012 single-locale JSON) — changes to `resume_entries.py` can silently empty the derived section; check `tests/unit` for skills coverage when editing resume structure.
- Resume/portfolio `skill_groups` docs now accept ANY well-formed slug (open taxonomy) — the catalog FK only constrains `technical_skills`/`skill_group_labels`, not document content.

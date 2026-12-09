---
area: skills
paths: src/job_tracker_api/api/routes/skills.py src/job_tracker_api/api/schemas/skills.py src/job_tracker_api/domain/skills.py src/job_tracker_api/domain/skill_derivation.py src/job_tracker_api/domain/skill_groups.py src/job_tracker_api/domain/portfolio_content.py src/job_tracker_api/domain/validation.py src/job_tracker_api/services/skills.py src/job_tracker_api/infrastructure/repositories/skills.py src/job_tracker_api/infrastructure/models/catalog.py
last-reviewed: f5d594d494bf96f341a4aa602c1f6784ed442179
---

# Skills catalog

## Product purpose

A canonical catalog mapping base technical skills (e.g. `react`) to user-managed skill-group slugs (e.g. `frontend`), with per-locale display labels — plus a derivation endpoint that turns a resume's skill evidence into a grouped Technical Skills section.

## Catalog (`/api/skills`)

- `GET|POST /api/skills`, `GET|PATCH|DELETE /api/skills/{id}`; Bearer auth.
- `?group=` filter (slug, cleaned via `clean_skill_group_name`; a well-formed but unknown group just yields an empty page — list does NOT require the group to exist). Duplicate normalized name → 409.
- Each skill carries a `labels` JSONB map (locale → display label); absent locale falls back to `name`. Settable on create, replaceable via PATCH `labels`.

## Skill groups (`/api/skill-groups`)

- The closed `SkillCategory` StrEnum was replaced by user-managed, open slug-based groups. `clean_skill_group_name` + `SKILL_GROUP_NAME_PATTERN`/`SKILL_GROUP_NAME_MAX_LENGTH` live in `domain/validation.py` (lowercase `[a-z0-9-]` slugs, max 50); `domain/portfolio_content.py` applies the cleaner to `SkillGroup.category`, while `domain/skill_groups.py` owns the group entities/errors/`clean_labels`. `TechnicalSkill.group`, `SkillDraft/Patch.group`, and `SkillGroupLabels.group` are plain `str`; `SkillCategory` is gone from `domain/portfolio.py`.
- `skill_groups` table (`SkillGroupModel`: surrogate `id` PK, unique slug `name`, `position` ordering) — migration `alembic/versions/0011_skill_groups.py` seeds the six legacy groups in enum order (positions 0–5) and makes `technical_skills.group` an FK (`ON UPDATE CASCADE`, `ON DELETE RESTRICT`) and `skill_group_labels.group` an FK (`CASCADE` both ways). New groups append at `max(position) + 1`; renames keep the position. Migration `0013_ai_tools_group.py` later added the `ai-tools` group (AI-assisted tools — `Cursor`, `Claude` catalog skills, en/pt-BR group labels) using conflict-safe `ON CONFLICT DO NOTHING` inserts and a `max(position) + 1` group position, since catalog rows may pre-exist via the API — existing rows are never reassigned or overwritten (this exact case crashed the first Render deploy on `uq_technical_skills_name_key`).
- Routes: `GET|POST /api/skill-groups`, `PATCH|DELETE /api/skill-groups/{group}` (`SkillGroupResponse`/`SkillGroupSummary` = name + position + skill_count + timestamps). Rename cascades to skills/labels via FK (`ON UPDATE CASCADE`); delete of a group that still owns skills → 409 (`SkillGroupInUseError`, registered in `api/errors.py`). `POST /api/skills`/`PATCH` reject unknown groups with 422 `DomainValidationError` via `SkillService._require_group` — referential integrity lives in the service, not domain validators.
- `domain/skill_groups.py` owns `SkillGroupDefinition`/`SkillGroupSummary`/`SkillGroupLabels` + `DuplicateSkillGroupError`/`SkillGroupNotFoundError`/`SkillGroupInUseError`; the `SkillRepository` protocol in `domain/skills.py` gained `list_groups`/`get_group`/`add_group`/`rename_group`/`delete_group`/`group_skill_counts` (fake in `tests/support/fakes/skill_repository.py` mirrors the migration seed order).
- Group-label endpoints (`/api/skill-group-labels[/{group}]`) take any well-formed slug path param and 404 on unknown group; `list_group_labels` returns one entry per persisted group (not per enum member).
- `derive_skill_groups` gained a `group_positions` param — derived groups sort by catalog `position` (unknown groups last, by name) instead of enum order; `SkillService.derive_for_application` builds the map from `list_groups()`.
- Downstream `.value` accesses removed: `matching_engine.py` and `apply_artifacts.py` treat `SkillGroup.category` as a plain str (see jobs-and-matching.md / automation.md).
- **State:** landed — migration is tracked, unit/integration/contract specs were rewritten (`test_skills*.py`, `test_portfolio.py`, `test_matching.py`, fakes), `openapi.json` was regenerated with the `/api/skill-groups` routes, and ADR `0021-technical-skills.md` carries the open-groups amendment.

## Resume skills derivation (`GET /api/applications/{id}/resume/skills`)

- Derives the grouped Technical Skills section from the application's resume document: skill tags on experience bullets and project `technologies` resolve through the catalog into `groups → items → evidence` (each item keeps the backing bullet/project as evidence).
- Tags that don't match a catalog skill return under `unmatched` — honest, not dropped. Derivation types/functions live in `domain/skill_derivation.py` (split from `domain/skills.py`, which keeps catalog entities and the repository protocol); `services/skills.py` and API schemas import from the new module.

## Pitfalls

- Normalization: duplicate detection is on normalized names — check `clean_*` helpers before assuming case/format sensitivity. Group names are validated by `clean_skill_group_name` (slug pattern), but referential integrity (group must exist) is enforced in `SkillService`, not the domain validators.
- Slug-shape enforcement at schema boundary: `TagSlug`/`SkillGroupName` types carry the slug pattern into the OpenAPI schema, so non-slug values (e.g. `ReactJS` vs `react`) return 422 at the API boundary instead of being silently dropped. This applies to job tags, skill group names, and touchpoint tags.
- Evidence derivation depends on resume document shape (ADR 0012 single-locale JSON) — changes to `resume_entries.py` can silently empty the derived section; check `tests/unit` for skills coverage when editing resume structure.
- Resume/portfolio `skill_groups` docs now accept ANY well-formed slug (open taxonomy) — the catalog FK only constrains `technical_skills`/`skill_group_labels`, not document content.

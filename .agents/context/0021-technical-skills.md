# ADR 0021 — Technical-skill catalog and resume skills derivation

## Status

Accepted

## Context

Resumes already carry per-bullet skill tags (`ExperienceBullet.skills`) and
project `technologies`, but there is no canonical registry mapping a base
technical skill ("react") to a skill group ("frontend"). Without one, the
Technical Skills section cannot be derived deterministically from the
evidence that backs each skill.

## Decision

- `technical_skills` table (one table, per request): `id`, `name` (display),
  `name_key` (normalized lookup key, `UNIQUE`), `group` TEXT, timestamps.
- `group` reuses the existing `SkillCategory` enum
  (`frontend`/`backend`/`databases`/`distributed`/`cloud`/`testing`) — the
  same taxonomy as resume `skill_groups`, so derived output maps directly
  onto that document shape. New categories are an enum addition, not a
  migration.
- `name_key` = casefolded, whitespace-collapsed name; uniqueness and all
  lookups go through it, so "React"/"react"/"  react  " collide.
- API: `GET|POST /api/skills`, `GET|PATCH|DELETE /api/skills/{id}`,
  `?group=` filter, bounded pagination. Duplicate name → 409.
- `GET /api/applications/{id}/resume/skills` derives the section: collects
  tags from experience bullets and project `technologies`, resolves each
  against the catalog, and returns `groups → items → evidence` where
  evidence cites the backing bullet (`source=experience`, company/role
  label) or project (`source=project`, title/summary). Tags absent from the
  catalog are returned under `unmatched` so gaps are visible. Evidence is
  capped at 10 entries per skill.
- Derivation is read-only — it never mutates the resume document; writing
  the section back is a client concern.
- Schema folds into pending migration `0004` per ADR 0014.

## Consequences

- Bullet/project tags that are not cataloged surface as `unmatched` rather
  than being silently dropped or guessed into a group.
- The catalog is global (not per-locale/per-application), matching the
  singleton-portfolio model.

## Amendment (2026-12): per-locale labels

The catalog UI needs to localize display names without forking the
canonical `name`/`group` keys. Decision: `technical_skills.labels` JSONB
(locale -> label, blank locales dropped, max 20 locales / 100 chars per
label, keys validated as BCP-47-style tags) plus a `skill_group_labels`
table holding the same map per `SkillCategory`. Exposed as `labels` on
skill payloads (create/PATCH replace semantics) and
`GET|PUT /api/skill-group-labels[/{group}]`. Derivation still keys on
`name`, so labels never affect matching.

## Amendment (2026-11): open skill groups

The closed `SkillCategory` enum is replaced by user-managed skill groups.
A new `skill_groups` table (`name` slug + `position` ordering) is the
canonical group registry; the six legacy categories are seeded in their
original enum order. Group names are lowercase `[a-z0-9-]` slugs
validated by `clean_skill_group_name` (`SKILL_GROUP_NAME_PATTERN`,
`SKILL_GROUP_NAME_MAX_LENGTH` in `domain/validation.py`).
`SkillGroup.category`, `TechnicalSkill.group`, `SkillDraft/Patch.group`,
and `SkillGroupLabels.group` are plain `str`; `domain/portfolio.py` no
longer exports `SkillCategory`.

- API gains `GET|POST /api/skill-groups` and
  `PATCH|DELETE /api/skill-groups/{group}`; payloads expose `position` and
  `skill_count`. `/api/skill-group-labels[/{group}]` accepts any slug path
  param and 404s on unknown groups.
- Referential integrity lives in `SkillService` (`_require_group` → 422
  `DomainValidationError` on unknown groups for skill create/PATCH), not in
  domain validators — resume/portfolio documents may carry any well-formed
  slug since they are not catalog-constrained.
- `technical_skills.group` and `skill_group_labels.group` become real
  foreign keys to `skill_groups.name`: renames cascade
  (`ON UPDATE CASCADE`), labels cascade-delete, and deleting a group that
  still owns skills → 409 (`SkillGroupInUseError`).
- Derivation ordering moves from enum order to catalog `position`:
  `derive_skill_groups` takes a `group_positions` map; unknown groups sort
  last by name.
- Schema lands in migration `0011_skill_groups`, superseding the
  "folds into pending migration 0004" note above (ADR 0014 single-
  migration policy applies to the new revision, not retroactively).

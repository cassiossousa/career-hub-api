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

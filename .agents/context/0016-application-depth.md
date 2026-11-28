# ADR 0016: Application depth — timeline events, follow-up dates, tags

## Status

Accepted — 2026-11-20

## Context

The frontend audit identified three gaps in the application pipeline:
users could not see *when* an application changed state, could not
schedule follow-ups ("remind me to check on this in a week"), and could
not organize applications beyond the single `status` field. All three
are standard capabilities in consumer job trackers (Huntr, Teal, Simplify)
and every serious ATS exposes an activity/audit timeline per application
(Greenhouse, Lever, Ashby all record per-application activity feeds).

## Decision

1. **`application_events` table** — an append-only audit log:
   `id`, `application_id` (FK `ON DELETE CASCADE`), `kind` (TEXT),
   `payload` (JSONB), `created_at`, indexed on `(application_id, created_at)`.
   Kinds are a closed `StrEnum`: `created`, `status_changed`,
   `note_added`, `follow_up_set`, `follow_up_cleared`.

2. **Events are written in the same transaction as the mutation.** The
   service compares before/after state on `PATCH` and appends an event
   per changed field; `POST` always appends `created`. No event is
   emitted when a patch is a no-op (same status, same notes). Because
   repositories only `flush()` and the request-scoped session commits
   once, the timeline can never diverge from application state.

3. **`applications.follow_up_at`** — nullable `TIMESTAMPTZ` with a
   partial index (`WHERE follow_up_at IS NOT NULL`). Must be
   timezone-aware at the domain boundary. List filters `followUp=due`
   (`<= now`) and `followUp=upcoming` (`> now`) evaluate against the
   database clock at query time — no stored "is_due" flag that can go
   stale.

4. **`applications.tags`** — `TEXT[] NOT NULL DEFAULT '{}'`. Tags are
   normalized in the domain (`clean_tags`): lowercased, stripped,
   deduplicated, sorted, slug-pattern (`^[a-z0-9]+(?:-[a-z0-9]+)*$`),
   ≤ 20 entries of ≤ 40 chars. Normalization at the domain layer (not
   the API) keeps the invariant regardless of caller.

5. **`GET /api/applications/{id}/events`** — paginated, newest first,
   standard envelope. Returns 404 when the application does not exist.

## Consequences

- PATCH now costs one extra SELECT (to diff before/after) plus one
  INSERT per changed field — reflected in the updated query budget
  (POST ≤ 5 statements).
- The event payload is deliberately small (`{"from","to"}`,
  `{"at": isoformat}`, `{"status"}`); payloads never contain notes
  text, keeping the log free of duplicated user content.
- `followUpAt: null` in a PATCH is an explicit clear
  (`follow_up_cleared` event); absence of the field leaves it unchanged.
  The domain `ApplicationPatch` encodes this as `clear_follow_up`
  because `None` already means "unchanged".
- Tags are array-containment filtered (`tags @> ARRAY[tag]`) — exact
  slug match, served by a GIN index if tag filtering becomes hot.
  Deliberately no GIN index yet: the table is small and the partial
  `follow_up_at` index covers the queue view.

## Prior art

- Greenhouse / Lever / Ashby activity feeds: immutable per-record event
  logs with typed kinds and JSON payloads.
- Linear / Jira: `followUpAt`-style "snooze until" timestamps with
  partial indexes for due-queue scans.
- Gmail labels / Notion tags: normalized slug tags stored as arrays,
  filtered by containment.

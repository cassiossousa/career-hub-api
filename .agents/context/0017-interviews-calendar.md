# ADR 0017: Interviews CRUD + deterministic iCalendar feed

## Status

Accepted — 2026-11-21

## Context

Job seekers run interview pipelines: multiple rounds per application,
each with a time, mode, and outcome. Every consumer tracker (Huntr,
Teal, Simplify) and every ATS (Greenhouse, Lever, Ashby) models
interviews as first-class records, and calendar export (.ics) is the
standard bridge into Google/Apple/Outlook calendars.

## Decision

1. **`interviews` table** — `id`, `application_id` (FK `ON DELETE
   CASCADE`), `scheduled_at TIMESTAMPTZ NOT NULL`, `duration_minutes`,
   `mode` (`onsite|remote|video|phone`), `round_label`, `location`,
   `notes`, `outcome` (`pending|completed|cancelled|no_show`,
   `NOT NULL DEFAULT 'pending'`), `created_at`, `updated_at`.
   Indexed on `scheduled_at` and `application_id`.

2. **CRUD surface** — `GET|POST /api/applications/{id}/interviews`,
   `GET|PATCH|DELETE /api/interviews/{id}`. Past `scheduled_at` values
   are allowed (a completed historical round is legitimate data); the
   UI warns instead of the API rejecting.

3. **Nullable-field clearing** — `InterviewPatch` uses explicit
   `clear_*` flags, mirroring `ApplicationPatch.clear_follow_up`:
   JSON `null` (or a blank string for text fields) on a PATCH clears
   the column; absence leaves it unchanged.

4. **`GET /api/calendar.ics?from=&to=`** — `text/calendar` feed of
   interviews AND application follow-ups inside the range. Range
   bounds are optional (open-ended defaults); naive datetimes are
   rejected (422) to match the tz-aware invariant.

5. **Deterministic ICS** — `domain/calendar.py::render_ics` is pure:
   items in, bytes out. `DTSTAMP` is the source row's `updated_at`
   (interviews) or the application's `updated_at` (new column added in
   the same migration, maintained on every application UPDATE) — never
   the wall clock. Follow-ups render as all-day VEVENTs; interviews as
   timed VEVENTs (`DTEND` = `scheduled_at + duration`, default 60 min).
   Output uses CRLF, RFC 5545 TEXT escaping, and 75-octet line folding.

6. **Bounded feed** — each side queries at most
   `CALENDAR_ROW_LIMIT = 500` rows; applications and jobs are batch
   loaded (`list_by_ids`, `get_many`) so the feed costs a constant
   number of queries regardless of row count.

## Consequences

- `applications.updated_at` was added for DTSTAMP provenance; it is
  also generally useful (export ordering, future sync).
- Deleting an interview is a hard delete — the audit trail lives in
  `application_events`, which intentionally does not duplicate
  interview lifecycle events (kept out of scope; revisit if needed).
- The `.ics` filename/feed has no per-user calendar subscription
  semantics — clients import or subscribe to the URL with their API
  key; real auth is deferred work.

## Prior art

- RFC 5545 iCalendar — the interoperable calendar format used by
  Google Calendar, Outlook, and Apple Calendar import/export.
- Greenhouse/Lever/Ashby interview scheduling with calendar sync.
- Huntr/Teal follow-up reminders surfaced as all-day calendar events.
- CalDAV-style `METHOD:PUBLISH` feeds used by shared-calendar exports.

# ADR 0045: Recruiter interactions (conversation/interview log)

## Status

Accepted — 2026-12.

## Context

The tracker could record *scheduled* interview rounds (`interviews`,
ADR 0017) but had no place for recruiter contact that already happened:
an introductory call, a screening chat, an interview debrief — often
before any job posting or application exists. Users kept this context in
their heads or in chat logs, losing salary expectations, which resume
version was discussed, and the contact's details.

`interviews` is the wrong home: it requires an `application_id`, models
a scheduled round with `scheduled_at`/`mode`/`round_label`, and its
semantics (pending → completed) don't fit a retrospective log entry.

## Decision

A new top-level `interactions` entity — a log of recruiter contact that
already happened — with **optional** links rather than required ones.

- `occurred_on` (date, required) is the authoritative "when";
  `occurred_at` (tz-aware instant, optional) adds precision for timed
  calendar export. The two are deliberately independent — a user who
  only remembers the day still logs the interaction.
- `kind` (`conversation|interview|outreach|other`), `channel`
  (`phone|video|in_person|email|linkedin|other`), `outcome`
  (`positive|neutral|negative|next_steps`), free-text `notes`, a
  dedicated `transcript` column (bounded 40k chars — transcripts are
  data, not documents), and normalized slug `tags`.
- `contact_id` → `contacts`, `application_id` → `applications`,
  `resume_id` → `resumes`, all `ON DELETE SET NULL`: the log survives
  directory cleanup and never blocks deleting a contact.
- `company`/`role` are free text — recruiter chats routinely precede
  any job record, so nothing is required beyond `occurred_on`.
- Salary expectation is `salary_min`/`salary_max` + ISO-4217
  `salary_currency`; bounds require a currency (reuses the job salary
  rules). The UI offers none/single/range modes.
- Resume reference is `resume_kind`
  (`portfolio|tailored|custom_pdf|linkedin|other`) + free-text
  `resume_ref` + optional `resume_id` FK. `resume_id` must belong to the
  interaction's `application_id` — enforced in the service, including
  on PATCH over the *merged* state (patch + stored row), so partial
  updates can't produce a dangling link or a bound without currency.
- PATCH uses the established `clear_*` convention via
  `apply_patch_clears`: explicit JSON `null` clears non-text nullables,
  null-or-blank clears text fields.
- `GET /api/calendar.ics` emits every interaction as a VEVENT: timed when
  `occurred_at` is set, all-day from `occurred_on` otherwise — the same
  deterministic feed contract as interviews/follow-ups (ADR 0017).
  Linked or not, a logged recruiter contact belongs on the user's own
  calendar.

## Consequences

- Five endpoints: `GET|POST /api/interactions`,
  `GET|PATCH|DELETE /api/interactions/{id}`; list filters cover
  kind/channel/outcome/contact/application/date-range/q with bounded
  pagination.
- Migration `0014_interactions_salary_period` adds the table + indexes on
  `occurred_on`, `application_id`, `contact_id`, `kind`, `resume_id`.
- The frontend replaces the sidebar "Add job" flow with "Log
  interaction"; `POST /api/jobs` remains for API compatibility but is
  no longer surfaced in the UI.
- Interactions linked to an application surface in the Application Hub;
  every interaction also feeds `GET /api/calendar.ics`.

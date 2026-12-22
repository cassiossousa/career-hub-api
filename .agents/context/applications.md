---
area: applications
paths: src/job_tracker_api/api/routes/applications.py src/job_tracker_api/api/routes/interviews.py src/job_tracker_api/api/routes/contacts.py src/job_tracker_api/api/routes/application_contacts.py src/job_tracker_api/api/routes/offers.py src/job_tracker_api/api/routes/cover_letters.py src/job_tracker_api/api/routes/touchpoints.py src/job_tracker_api/domain/applications.py src/job_tracker_api/domain/application_events.py src/job_tracker_api/domain/touchpoints.py src/job_tracker_api/services/applications.py src/job_tracker_api/services/touchpoints.py
last-reviewed: b117ec7179a02cf9e903fedc1c16d983d6efee36
---

# Applications pipeline

## Product purpose

The tracker core: one application per job, moving through a hiring pipeline with a full audit trail, interview schedule, contact directory, offer records, cover letters, and a touchpoints log (recruiter conversations/interviews that already happened, optionally linked to applications/contacts).

## Pipeline & events

- Statuses: `saved → applied → screening → interview → offer`, plus terminal-ish `rejected`/`withdrawn`. One application per job.
- Mutations append rows to `application_events` in the SAME transaction; `GET /api/applications/{id}/events` reads the timeline (ADR 0016). Event kinds live in `domain/application_events.py` — apply runs append `apply_llm_draft`/submission records; resume tailoring appends `resume_tailoring` events whose tokens count toward the same monthly LLM budget killswitch (`llm_tokens_since` sums both kinds).
- List filters include `followUp=due|upcoming` (against `followUpAt`, tz-aware timestamp) and `tag=` (normalized slugs). `submittedAt` is stamped write-once on submit.

## Interviews (`/api/applications/{id}/interviews`, `/api/interviews/{id}`)

- Scheduled rounds with `mode`, nullable fields, `outcome`; PATCH clears fields via explicit null/blank.
- `GET /api/calendar.ics` emits a deterministic RFC 5545 feed of interviews + follow-ups — `DTSTAMP` comes from row `updated_at`, NEVER the wall clock (ADR 0017). Determinism is a hard requirement; don't "fix" timestamps to now().

## Contacts (`/api/contacts`, `/api/applications/{id}/contacts`)

- Routes split for the module cap: `api/routes/contacts.py` owns the global directory CRUD; `api/routes/application_contacts.py` owns the per-application attach/detach/list link routes (both feed `services/contacts.py`).
- Global directory linked per application; at most one `is_primary` per application (partial unique index + service demotion; `?primary=true` on attach). 409 on duplicate link (ADR 0018).

## Touchpoints (`/api/touchpoints`, `/api/touchpoints/{id}`)

- Recruiter contact log (conversations, interviews, outreach) that already happened — standalone entity with optional links to `contacts`/`applications`/`resumes` (ADR 0045). `occurred_on` (date, required) is the authoritative "when"; `occurred_at` (tz-aware instant, optional) adds precision for calendar export.
- Fields: `kind` (conversation/interview/outreach/other), `channel` (phone/video/in_person/email/linkedin/other), `outcome` (positive/neutral/negative/next_steps), free-text `notes`/`transcript` (bounded 40k chars), salary bounds (`salary_min`/`salary_max` + `salary_currency` ISO-3), normalized slug `tags`, and optional `contact_id`/`application_id`/`resume_id` (FKs with `ON DELETE SET NULL`).
- `resume_id` must belong to the touchpoint's `application_id` — enforced in the service, including on PATCH over the merged state.
- `GET /api/calendar.ics` emits every touchpoint as a VEVENT: timed when `occurred_at` is set, all-day from `occurred_on` otherwise — same deterministic feed contract as interviews/follow-ups (ADR 0017).

## Offers (`/api/applications/{id}/offers`, `/api/offers`)

- Compensation records: `currency` ISO-3, salary range, equity/benefits notes; statuses `received|negotiating|accepted|declined|expired`. **At most one `accepted` offer per application** — second accept → 409 (ADR 0019).

## Cover letters (`/api/applications/{id}/cover-letter`)

- One plain-text single-locale letter per application; PUT upserts; editable for the application's whole life — no lock-on-submit (ADR 0020). Deliberately unlike resumes.

## Freeze status (2026-12 reorientation)

CRM-depth surfaces — contacts, interviews + calendar.ics, offers, cover letters, touchpoints, annotations, export, filter presets, duplicates — are frozen: fully functional, no new work unless explicitly reopened. Pipeline status transitions, `application_events`, follow-ups, tags, and notes remain the active surface.

## Pitfalls

- Resume lock: once an application leaves `saved`, its resume document is frozen — PUT returns 409 `resume_locked` (see documents.md).
- All mutations must keep events + entity writes atomic in one transaction — the session commits once at request teardown (see platform.md).

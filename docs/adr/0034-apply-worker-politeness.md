# ADR 0034 — Apply-worker politeness and dedup guard

## Status

Accepted (2026-12-12)

## Context

Phase 4 hardening for the apply worker. Two risks remained after the
manual-submit pivot (ADR 0032):

- **Politeness**: `inspect_next` drains the whole `queued` backlog
  back-to-back. `PoliteHttpClient` already paces per-host requests and
  retries 429s, but nothing bounded *how many* employer sites the worker
  touches per day — a large queue could look like a scrape.
- **Double-apply dedup**: `enqueue` already requires a `saved`
  application with no active run, but a run could outlive the
  application: the human marks the application `applied` (manual
  submit) while a run sits in review, and approval would still succeed,
  parking an `approved` run for an already-submitted application.

## Decision

- `services/apply_politeness.py` (`ApplyInspectLimiter`) enforces daily
  budgets — global and per target domain — checked inside
  `ApplyRunProcessor._inspect_run` before the ATS call. Counters are
  in-memory per worker process (a restart resets them; accepted v1 —
  the caps are a politeness floor, not billing control). `<= 0`
  disables a cap. Settings: `APPLY_INSPECT_GLOBAL_DAILY_LIMIT` (100),
  `APPLY_INSPECT_DOMAIN_DAILY_LIMIT` (20),
  `APPLY_INSPECT_JITTER_SECONDS` (2.0).
- On exhaustion the processor raises `ApplyInspectDeferred`; the
  claimed run transitions `inspecting → queued` (new legal edge) and
  `inspect_next` returns `None`, ending the drain until the next tick.
  Runs are never failed or skipped for budget reasons.
- `apply_worker` builds one limiter per process (shared across
  `--interval` ticks) and sleeps `random.uniform(0, jitter)` between
  handled runs.
- `ApplyRunReviewer._approve` now verifies the application is still
  `saved` before approving; otherwise it raises `ApplyRunConflictError`
  (409). This is the `already_applied` dedup guard — approval is the
  commit point, so guarding there covers every path into it.

## Consequences

- A queued backlog drains at a bounded, jittered rate; per-domain caps
  stop any single employer site from seeing a burst.
- Deferred runs keep their place in FIFO order — no starvation of
  later domains, at the cost of slower catch-up after budget resets.
- Approving a run for an application that already moved past `saved`
  is now a clean 409 instead of a silent parked run.
- In-memory counters mean a worker restart grants a fresh daily
  budget; if stronger guarantees are needed later, persist counters in
  Postgres behind the same `try_acquire` contract.

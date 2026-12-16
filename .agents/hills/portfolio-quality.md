---
hill: portfolio-quality
area: services/portfolio*, domain/portfolio*, api/routes/portfolio.py, api/routes/facts.py, infrastructure (portfolio + profile-facts persistence)
last-measured: 2026-12-02 @ registered
---

# Portfolio quality climb

## Baseline

Precondition: **at least one resume must have been tailored for at least
one role** (a `PUT /api/applications/{id}/resume` tailored document saved
while the application was `saved`, with the tailoring registered per the
AGENTS.md rule). Until that exists this hill is `registered` — loops must
not run.

Once unlocked, the portfolio under climb is the singleton `GET/PUT
/api/portfolio` store (one content document per locale + shared `filters`)
plus the `/api/facts` profile-fact catalog — the two sources that feed
resume baselines, fill-plan `slots`, and proposed answers. Measured state
at registration (production, 2026-12-02): portfolio `basics` carried only
`fullName`/`headline`/`subtitle`/`links` (github+linkedin) — no
`location`, no `email` link; `/api/facts` was empty; fill-plan for
application 1 emitted only 5 slots (name parts, linkedin, github).

## Fitness

Not a single number — a research + bounded-improvement loop:

1. **Measure** — diff what the portfolio+facts can currently answer
   against what real application forms ask: `GET /api/apply-runs/{id}/fill-plan`
   `slots` coverage, `GET /api/applications/{id}/tailoring`
   `missingTerms`/`unmetRequirements`, and the fields a real ATS wizard
   surfaces (Sólides `/curriculo` walkthrough notes count as evidence).
   Record the gap list in this file's "Gap log" section.
2. **Improve** — land at most ONE bounded change per loop, in strict
   priority order:
   a. **Truthful data the user actually has** — fill portfolio `basics`
      gaps (location, email/website links), add `education`/
      `certifications`/`languages` content that exists, and register real
      profile facts (`PUT /api/facts/{key}`) for canonical slots
      (contact, work authorization, compensation, logistics,
      demographics, preferences).
   b. **Content quality** — tighten summaries/bullets/skill groups so
      deterministic match (`GET /api/applications/{id}/match`) and
      tailoring suggestions improve without inventing facts.
   c. **Contract/coverage** — only if (a)/(b) are exhausted: extend the
      canonical-slot table or fact categories where real forms demand it
      (domain change → `verify_all.py` + mutation diff).
3. **Verify** — re-run the measurement: the targeted gap must measurably
   shrink (slot appears in fill-plan, term leaves `missingTerms`, fact
   resolves a field). Live API checks against the deployed env count;
   local-only proof does not.

## Target

Every loop either (a) converts a recorded gap into resolvable data, or
(b) raises match/tailoring signal for the portfolio as a whole. Value is
measured against real forms the user actually applies to — never generic
"more content" churn.

## Integrity rules

- **Never fabricate candidate data.** Facts, contact details, authorization
  answers, compensation expectations, and demographics must come from the
  user or be explicitly confirmed — a plausible-sounding invention is a
  failed loop, not a win. "Improve the portfolio" means surfacing truth,
  not inflating it.
- **Register every tailoring.** Any resume/cover-letter tailoring —
  including test and dry runs — is recorded via application `notes`
  (emits `note_added`) per the AGENTS.md ruling; silent edits are a
  violation.
- Portfolio/facts writes go through the API (`PUT /api/portfolio`,
  `PUT /api/facts/{key}`) or Alembic-backed seeds — never direct DB edits,
  never committed dumps of personal data into the repo.
- Facts carry honest `sensitivity` (`pii` for contact/identity data) and
  `category`; keys stay lowercase slugs.
- One bounded change per loop, own commit; gate changes need approval.

## Environment

Local for code changes; **production API access required for measurement
and improvement** (the portfolio lives in the deployed DB — local
`SYNC_LOCAL=false` means local verify cannot see it). Browser for real
ATS form evidence (manual step, documented in loop log).

## Gap log

| Date | Gap | Evidence | Status |
| ---- | --- | -------- | ------ |
| 2026-12-02 | basics.location null, no email link | `GET /api/portfolio` pt-BR/en docs | open |
| 2026-12-02 | `/api/facts` empty — no contact/auth/compensation/logistics facts | `GET /api/facts` total=0 | open |
| 2026-12-02 | fill-plan slots = 5 (name×3, linkedin, github) only | `GET /api/apply-runs/1/fill-plan` | open |
| 2026-12-02 | Sólides pt-BR field labels unmatched by backend `_FIELD_SLOTS` (EN-only patterns) | extension `SLOT_PATTERNS` diff | mitigated — pt-BR patterns + diacritic normalization added; deploy pending |
| 2026-12-02 | Sólides "Outras" step fields have no canonical slots: RG, CNH, estado civil, CEP/endereço (bairro/rua/num/complemento), indicado, e-mail secundário | live `/curriculo?aba=outras-informacoes` walkthrough | open |
| 2026-12-02 | Sólides diversity/estado civil/cidade/estado fields are `role=combobox` custom dropdowns — extension `extractFields` skips them entirely | live walkthrough + `fillEngine.ts` classify | open |
| 2026-12-02 | Vídeo apresentação + Instagram/Facebook must NEVER be filled (user rule: required video ⇒ don't apply) | user directive 2026-12-02 | done — `NEVER_FILL` denylist in extension `matchSlot` |

## Loop log

| Date | HEAD | Metric before→after | Change | Outcome |
| ---- | ---- | ------------------- | ------ | ------- |
| 2026-12-02 | — | precondition pending | hill registered; awaiting first tailored resume | registered |

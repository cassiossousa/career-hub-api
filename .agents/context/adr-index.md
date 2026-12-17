# Architecture Decision Records

Every significant architectural or library choice in this repo is recorded
here, with the prior art (which organizations use the technology) that
justified it. When a decision changes, add a new ADR and mark the old one
`Superseded by ADR-XXXX` — do not rewrite history.

| ADR | Decision |
|-----|----------|
| [0001](0001-runtime-web-framework.md) | FastAPI + Uvicorn runtime |
| [0002](0002-persistence-sqlalchemy-alembic-psycopg.md) | SQLAlchemy 2 + Alembic + psycopg 3 |
| [0003](0003-pydantic-settings-validation.md) | Pydantic 2 + pydantic-settings |
| [0004](0004-packaging-uv.md) | uv + uv.lock packaging |
| [0005](0005-testing-toolchain.md) | pytest + coverage + Testcontainers |
| [0006](0006-static-analysis-toolchain.md) | Ruff, strict mypy, import-linter, security scanners |
| [0007](0007-api-design-contract.md) | API contract, auth, request handling |
| [0008](0008-deployment-operations.md) | Docker + Render + backup/restore ops |
| [0009](0009-toolkit-evidence-matrix.md) | Static-analysis toolkit evidence |
| [0010](0010-job-tracker-domain.md) | Job-tracker domain model (jobs/applications/portfolio) |
| [0011](0011-resume-document.md) | Per-application resume documents (JSON, lock-on-submit) |
| [0012](0012-single-locale-documents.md) | Single-locale resume/portfolio documents |
| [0013](0013-test-layout.md) | Mirrored, layer-scoped unit-test tree |
| [0014](0014-single-migration-policy.md) | One unmerged migration at a time |
| [0015](0015-runtime-match-scoring.md) | Runtime-only deterministic match scoring (never stored) |
| [0016](0016-application-depth.md) | Application timeline events, follow-up dates, tags |
| [0017](0017-interviews-calendar.md) | Interview scheduling + deterministic iCalendar feed |
| [0018](0018-contacts.md) | Contact directory + per-application links |
| [0019](0019-offers.md) | Offer records + single-accept invariant |
| [0020](0020-cover-letters.md) | Per-application cover letters (plain text, upsert) |
| [0021](0021-technical-skills.md) | Technical-skill catalog + derived skills section |
| [0022](0022-filter-presets.md) | Job tags + saved filter presets |
| [0023](0023-application-export.md) | Application export CSV/JSON |
| [0024](0024-ingestion-pipeline.md) | Job ingestion pipeline + scrapers |
| [0025](0025-guardrail-catalog-delta.md) | Guardrail catalog delta + effectiveness scorecard pointer |
| [0026](0026-public-portfolio-languages.md) | Public read-only portfolio languages endpoint |
| [0027](0027-profile-facts.md) | Profile facts store (recurring application answers) |
| [0028](0028-guardrail-catalog-delta-2.md) | Guardrail catalog delta 2 (105-item audit) |
| [0029](0029-apply-runs.md) | Apply-run state machine and worker boundary |
| [0030](0030-ats-adapters.md) | ATS adapter protocol and provider detection |
| [0031](0031-llm-answer-drafts.md) | LLM answer drafting for apply runs |
| [0032](0032-manual-submit.md) | Manual-submit failsafe: no automated ATS submission |
| [0033](0033-llm-optional-fallbacks.md) | Deterministic cover-letter fallback (LLM optional) |
| [0034](0034-apply-worker-politeness.md) | Apply-worker daily caps, jitter, and dedup guard |
| [0035](0035-resume-document-schema.md) | Resume document schema versioning + dry-run tailoring |
| [0036](0036-board-fetchers-ranking-dedup.md) | Greenhouse/Lever fetchers, bulk ranking, duplicate scan |
| [0037](0037-generic-apply-checklist.md) | Generic apply checklist for uninspectable forms |
| [0038](0038-ats-match-engine-v2.md) | ATS-grade match scoring: ingestion truth + engine v2 |
| [0039](0039-apply-fill-extension.md) | Browser-extension fill-assist ("Almost Apply") |
| [0040](0040-public-portfolio-site.md) | Public portfolio site document endpoint |
| [0041](0041-public-github-projects.md) | Public GitHub projects feed (repos + READMEs) |
| [0042](0042-complexity-gate-parity.md) | Complexity-gate parity with career-hub ESLint pack |
| [0043](0043-regression-test-gate.md) | Diff-aware new-code regression-test gate |
| [0044](0044-diff-coverage-gate.md) | Diff-coverage (patch coverage) gate |
| [0045](0045-recruiter-touchpoints.md) | Recruiter touchpoints: conversation/interview log |
| [0046](0046-salary-benchmarking.md) | Salary expectation benchmarking (percentiles, FX/period normalization) |
| [0047](0047-localized-github-projects.md) | Localized GitHub projects inside the portfolio site payload |

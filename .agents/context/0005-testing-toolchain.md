# ADR 0005: pytest + coverage + Testcontainers for tests

Status: Accepted
Date: 2025-01-01

## Context

The repo had zero tests. We need unit tests for pure logic, contract tests for
the HTTP surface, and real-database integration tests — without mocks that
only confirm their own configuration.

## Decision

- **pytest** (+ `pytest-cov`, `pytest-timeout`) as the runner; strict markers,
  120s timeout.
- **coverage.py** with branch coverage and a 90% floor on
  `src/job_tracker_api`.
- **Testcontainers** `PostgresContainer("postgres:16-alpine")` for integration
  tests; `alembic upgrade head` runs against the container before tests.
- Integration tests **fail hard** if Docker is unavailable — no silent skips.

## Rationale and prior art

- pytest is the de-facto Python test framework; the vast majority of PyPI
  projects use it.
- Testcontainers is the standard container-based integration-testing library
  across languages. Documented users include **Spotify, Google, Oracle, and
  Zalando** (InfoWorld), and Docker's acquisition announcement cites
  **DoorDash, Netflix, Spotify, and Uber**. Docker acquired AtomicJar
  (Testcontainers' maker) in 2025.
- Testing against real PostgreSQL catches dialect/constraint issues that
  SQLite or mocks cannot (identity columns, `timestamptz`, check
  constraints).

## Consequences

- Contract tests use FastAPI's `TestClient` with dependency overrides only to
  isolate auth/routing behavior; business logic is covered by unit tests with
  fake repositories (state assertions, not call-count theater).
- `tests/integration` is marked `integration`; unit/contract suites run
  without Docker.
- Note: Starlette's TestClient currently emits a deprecation warning
  preferring `httpx2` over `httpx`; we keep `httpx` until the ecosystem
  settles and will migrate when `httpx2` is the stable path.

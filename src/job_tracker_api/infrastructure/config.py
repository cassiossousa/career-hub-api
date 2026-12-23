"""Environment configuration. This is the only module allowed to read env vars."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from job_tracker_api.domain.job_types import JobSource

# SecretStr + fail-closed API key rationale: .agents/context/0003-pydantic-settings-validation.md
MIN_API_KEY_LENGTH = 32


def normalize_database_url(url: str) -> str:
    """Normalize Render/Postgres URLs to the SQLAlchemy psycopg3 driver."""
    if url.startswith("postgresql://"):
        return f"postgresql+psycopg://{url.removeprefix('postgresql://')}"
    if url.startswith("postgres://"):
        return f"postgresql+psycopg://{url.removeprefix('postgres://')}"
    return url


def get_database_url() -> str:
    """Read DATABASE_URL for tooling (Alembic) without requiring API_KEY."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL environment variable is required")
    return normalize_database_url(url)


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: SecretStr = SecretStr("")
    api_key: SecretStr = SecretStr("")
    environment: Literal["development", "test", "production"] = "development"
    cors_allowed_origins: str = ""
    enable_docs: bool | None = None
    port: int = 8000
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_statement_timeout_ms: int = 5000
    db_idle_in_transaction_timeout_ms: int = 10000
    # TCP connect timeout: a paused/unreachable Postgres must fail fast,
    # not hang workers (see scripts/chaos_db.py).
    db_connect_timeout_seconds: int = 3
    # When false, ingestion fetchers become honest "unsupported" failures
    # instead of live third-party scraping — scripts/fuzz_api.py sets this
    # so contract fuzzing never performs unbounded network fetches.
    ingestion_live_fetch: bool = True
    # Zero-config ingestion sources (remote boards, Empregos, Cate SP,
    # Gupy) scrape with no extra setup — each must be opted in here.
    # Default keeps only Sólides. Board (Greenhouse/Lever/Ashby) and
    # Google Jobs sources are gated by their own INGESTION_* settings
    # below and are not listed here. Empty disables every zero-config
    # source.
    ingestion_sources: str = "solides"
    # Staleness expiry: after a successful source run, jobs of that
    # source not re-ingested for this many days get closed_at stamped.
    # Covers partial feeds where absence from one listing proves
    # nothing. <= 0 disables.
    ingestion_stale_days: int = 30
    # LLM answer drafting (apply runs): all three must be set and the
    # monthly token budget must be positive, otherwise drafting is off.
    llm_base_url: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = ""
    llm_monthly_token_budget: int = 0
    # LLM resume tailoring (ADR 0035): separate opt-in on top of llm_* —
    # resume documents contain contact PII. Dry-run only: drafts are never
    # persisted without the human saving via PUT /resume.
    llm_resume_tailoring_enabled: bool = False
    # LLM requirement extraction during ingestion (opt-in on top of llm_*):
    # post-ingest pass patches jobs whose heuristic extraction found few
    # requirements. Process-local token budget; see services/
    # requirement_extract_llm.py.
    llm_requirement_extraction_enabled: bool = False
    # Board ingestion sources (ADR 0036): comma-separated Greenhouse board
    # tokens, Lever company slugs, and Ashby org slugs. Empty lists leave
    # those fetchers honestly unsupported instead of scraping unbounded
    # boards.
    ingestion_greenhouse_boards: str = ""
    ingestion_lever_companies: str = ""
    ingestion_ashby_orgs: str = ""
    # Google Jobs via SerpApi (paid API): api_key + query are both
    # required — empty means the fetcher records an honest failed run.
    # ``gl`` is the two-letter country code; ``location`` is optional.
    ingestion_google_jobs_api_key: SecretStr = SecretStr("")
    ingestion_google_jobs_query: str = ""
    ingestion_google_jobs_location: str = ""
    ingestion_google_jobs_gl: str = "br"
    # Match-aware ingestion (prioritization only — scores are never
    # persisted, ADR 0015): Empregos `keyword` queries, an optional second
    # billed SerpApi query for Google Jobs, and Sólides'
    # `buscar_vagas_por_perfil` profile search. All default off/empty.
    ingestion_empregos_keywords: str = ""
    ingestion_google_jobs_match_query: str = ""
    ingestion_solides_profile_context: str = ""
    ingestion_solides_search_queries: str = ""
    # Apply-worker politeness (ADR 0034): daily caps on automated ATS
    # inspections and randomized jitter between runs. <= 0 disables a cap.
    apply_inspect_global_daily_limit: int = 100
    apply_inspect_domain_daily_limit: int = 20
    apply_inspect_jitter_seconds: float = 2.0
    # Public portfolio GitHub projects feed (ADR 0041): the owner's login
    # plus an optional token (empty = unauthenticated, 60 req/hr). The
    # token stays server-side; the endpoint only exposes public repo data.
    github_username: str = ""
    github_token: SecretStr = SecretStr("")
    github_projects_cache_ttl_seconds: int = 1800
    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "career-hub-api"

    @field_validator("api_key")
    @classmethod
    def _api_key_min_length(_cls: type[object], value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < MIN_API_KEY_LENGTH:
            raise ValueError(f"API_KEY must be at least {MIN_API_KEY_LENGTH} characters")
        return value

    @field_validator("ingestion_sources")
    @classmethod
    def _ingestion_sources_valid(cls, value: str) -> str:
        for token in (t.strip() for t in value.split(",") if t.strip()):
            try:
                JobSource(token)
            except ValueError:
                raise ValueError(f"unknown ingestion source {token!r}") from None
        return value

    @model_validator(mode="after")
    def _secrets_present(self) -> Settings:
        if not self.database_url.get_secret_value():
            raise ValueError("DATABASE_URL environment variable is required")
        if not self.api_key.get_secret_value():
            raise ValueError("API_KEY environment variable is required")
        return self

    @property
    def sqlalchemy_url(self) -> str:
        return normalize_database_url(self.database_url.get_secret_value())

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]

    @property
    def greenhouse_boards(self) -> tuple[str, ...]:
        return tuple(
            board.strip() for board in self.ingestion_greenhouse_boards.split(",") if board.strip()
        )

    @property
    def lever_companies(self) -> tuple[str, ...]:
        return tuple(
            company.strip()
            for company in self.ingestion_lever_companies.split(",")
            if company.strip()
        )

    @property
    def ashby_orgs(self) -> tuple[str, ...]:
        return tuple(org.strip() for org in self.ingestion_ashby_orgs.split(",") if org.strip())

    @property
    def ingestion_source_set(self) -> frozenset[JobSource]:
        return frozenset(
            JobSource(token.strip()) for token in self.ingestion_sources.split(",") if token.strip()
        )

    @property
    def empregos_keywords(self) -> tuple[str, ...]:
        return tuple(
            keyword.strip()
            for keyword in self.ingestion_empregos_keywords.split(",")
            if keyword.strip()
        )

    @property
    def solides_search_queries(self) -> tuple[str, ...]:
        return tuple(
            query.strip()
            for query in self.ingestion_solides_search_queries.split(";")
            if query.strip()
        )

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def docs_enabled(self) -> bool:
        if self.enable_docs is not None:
            return self.enable_docs
        return self.environment != "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()

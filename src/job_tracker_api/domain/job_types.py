"""Job domain primitives: enums, bounds, and shared validators.

Shared vocabulary used by both the write documents (``job_documents.py``)
and the read-side entity/filter/protocol (``jobs.py``). See
``.agents/context/0010-job-tracker-domain.md``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from job_tracker_api.domain.validation import DomainValidationError, clean_text

if TYPE_CHECKING:
    from pydantic import GetJsonSchemaHandler
    from pydantic.json_schema import JsonSchemaValue
    from pydantic_core import CoreSchema

TITLE_MAX_LENGTH = 200
COMPANY_MAX_LENGTH = 200
LOCATION_MAX_LENGTH = 200
AREA_MAX_LENGTH = 80
DESCRIPTION_MAX_LENGTH = 20000
URL_MAX_LENGTH = 2000
EXTERNAL_ID_MAX_LENGTH = 200
CONTRACT_TYPE_MAX_LENGTH = 80
SALARY_PERIOD_MAX_LENGTH = 20
REQUIREMENTS_MAX_COUNT = 100
REQUIREMENT_TEXT_MAX_LENGTH = 500
EMPHASIS_TERM_MAX_LENGTH = 120
MATCH_SCORE_MIN = 0
MATCH_SCORE_MAX = 100


class JobSource(StrEnum):
    GUPY = "gupy"
    SOLIDES = "solides"
    EMPREGOS_COM_BR = "empregos_com_br"
    SINE_BAHIA = "sine_bahia"
    CASA_DO_TRABALHADOR = "casa_do_trabalhador"
    REMOTE = "remote"
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    ASHBY = "ashby"
    GOOGLE_JOBS = "google_jobs"
    MANUAL = "manual"
    OTHER = "other"

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        # Job boards are added over time; declare the enum extensible so
        # oasdiff does not flag each new member as a breaking response change.
        schema = handler(core_schema)
        if isinstance(schema, dict):
            schema["x-extensible-enum"] = True
        return schema


class JobLevel(StrEnum):
    INTERN = "intern"
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"
    # Scraped postings rarely state seniority; UNKNOWN keeps ingestion
    # honest instead of guessing. Filter evaluation treats it like any
    # other level: filtered whenever a level whitelist excludes it.
    UNKNOWN = "unknown"


class JobArea(StrEnum):
    FRONTEND = "frontend"
    BACKEND = "backend"
    FULLSTACK = "fullstack"
    DATA = "data"
    DEVOPS = "devops"
    MOBILE = "mobile"
    QA = "qa"
    MANAGEMENT = "management"
    OTHER = "other"


class SalaryPeriod(StrEnum):
    """Pay cadence for disclosed salary values."""

    ANNUAL = "annual"
    MONTHLY = "monthly"
    HOURLY = "hourly"
    UNKNOWN = "unknown"


class JobSortOrder(StrEnum):
    POSTED_DESC = "posted_desc"


class JobFilterResult(StrEnum):
    UNEVALUATED = "unevaluated"
    PASSED = "passed"
    FILTERED_LEVEL = "filtered_level"
    FILTERED_LOCATION = "filtered_location"
    FILTERED_AREA = "filtered_area"
    FILTERED_REMOTE = "filtered_remote"
    FILTERED_AGE = "filtered_age"


class JobDiscardedFilter(StrEnum):
    """How ``GET /api/jobs`` treats soft-discarded postings."""

    EXCLUDE = "exclude"
    ONLY = "only"
    INCLUDE = "include"


# Salary columns are sa.Integer (Postgres int4); values above this overflow
# at the DB layer. Domain rejects them first so the API returns 422, not 500.
MAX_SALARY_VALUE = 2_147_483_647
# "Newest within N days" filter: 100 years is far beyond any real posting age,
# and unbounded values overflow datetime.timedelta at the repository layer.
MAX_AGE_DAYS = 36_500


def _require_aware_datetime(
    value: datetime | None, *, field: str, reject_future: bool = False
) -> datetime | None:
    if value is not None and value.tzinfo is None:
        raise DomainValidationError(f"{field} must be timezone-aware")
    if reject_future and value is not None and value > datetime.now(UTC):
        raise DomainValidationError(f"{field} must not be in the future")
    return value


def _require_nonneg_salary(value: int | None, name: str) -> None:
    if value is not None and value < 0:
        raise DomainValidationError(f"{name} must be non-negative")


def _require_salary_order(min_value: int | None, max_value: int | None) -> None:
    if min_value is not None and max_value is not None and min_value > max_value:
        raise DomainValidationError("salary_min must not exceed salary_max")


def _require_salary_bounds(value: int | None, label: str) -> None:
    if value is not None and value > MAX_SALARY_VALUE:
        raise DomainValidationError(f"{label} must not exceed {MAX_SALARY_VALUE}")


def _validate_salary(min_value: int | None, max_value: int | None) -> None:
    _require_nonneg_salary(min_value, "salary_min")
    _require_nonneg_salary(max_value, "salary_max")
    _require_salary_order(min_value, max_value)
    _require_salary_bounds(min_value, "salary_min")
    _require_salary_bounds(max_value, "salary_max")


def _as_enum[EnumT: StrEnum](value: EnumT | None, enum_cls: type[EnumT]) -> EnumT | None:
    """Coerce a raw value to the enum; members and None pass through."""
    if value is None or isinstance(value, enum_cls):
        return value
    return enum_cls(str(value))


def _validate_currency(value: str) -> str:
    cleaned = clean_text(value, field="currency", max_length=3)
    if len(cleaned) != 3 or not cleaned.isalpha():
        raise DomainValidationError("currency must be a 3-letter code")
    return cleaned.upper()

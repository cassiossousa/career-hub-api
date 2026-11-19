"""Job domain primitives: enums, bounds, and shared validators.

Shared vocabulary used by both the write documents (``job_documents.py``)
and the read-side entity/filter/protocol (``jobs.py``). See
``docs/adr/0010-job-tracker-domain.md``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from job_tracker_api.domain.validation import DomainValidationError, clean_text

TITLE_MAX_LENGTH = 200
COMPANY_MAX_LENGTH = 200
LOCATION_MAX_LENGTH = 200
AREA_MAX_LENGTH = 80
DESCRIPTION_MAX_LENGTH = 20000
URL_MAX_LENGTH = 2000
EXTERNAL_ID_MAX_LENGTH = 200
CONTRACT_TYPE_MAX_LENGTH = 80
REQUIREMENTS_MAX_COUNT = 100
REQUIREMENT_TEXT_MAX_LENGTH = 500
MATCH_SCORE_MIN = 0
MATCH_SCORE_MAX = 100
REQUIREMENT_WEIGHT_MIN = 1
REQUIREMENT_WEIGHT_MAX = 10
DEFAULT_REQUIREMENT_WEIGHT = 5


class JobSource(StrEnum):
    GUPY = "gupy"
    SOLIDES = "solides"
    EMPREGOS_COM_BR = "empregos_com_br"
    SINE_BAHIA = "sine_bahia"
    CASA_DO_TRABALHADOR = "casa_do_trabalhador"
    REMOTE = "remote"
    GOOGLE_JOBS = "google_jobs"
    MANUAL = "manual"
    OTHER = "other"


class JobLevel(StrEnum):
    INTERN = "intern"
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"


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


class JobSortOrder(StrEnum):
    POSTED_DESC = "posted_desc"
    MATCH_SCORE_DESC = "match_score_desc"
    MATCH_SCORE_ASC = "match_score_asc"


class JobFilterResult(StrEnum):
    UNEVALUATED = "unevaluated"
    PASSED = "passed"
    FILTERED_LEVEL = "filtered_level"
    FILTERED_LOCATION = "filtered_location"
    FILTERED_AREA = "filtered_area"
    FILTERED_REMOTE = "filtered_remote"
    FILTERED_AGE = "filtered_age"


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


def _validate_salary(min_value: int | None, max_value: int | None) -> None:
    if min_value is not None and min_value < 0:
        raise DomainValidationError("salary_min must be non-negative")
    if max_value is not None and max_value < 0:
        raise DomainValidationError("salary_max must be non-negative")
    if min_value is not None and max_value is not None and min_value > max_value:
        raise DomainValidationError("salary_min must not exceed salary_max")
    for label, value in (("salary_min", min_value), ("salary_max", max_value)):
        if value is not None and value > MAX_SALARY_VALUE:
            raise DomainValidationError(f"{label} must not exceed {MAX_SALARY_VALUE}")


def _validate_match_score(value: int | None) -> None:
    if value is not None and not MATCH_SCORE_MIN <= value <= MATCH_SCORE_MAX:
        raise DomainValidationError(
            f"match_score must be between {MATCH_SCORE_MIN} and {MATCH_SCORE_MAX}"
        )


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

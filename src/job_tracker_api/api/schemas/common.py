"""Shared API schema primitives: camelCase aliases, UTC-Z datetimes, errors."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_serializer

from job_tracker_api.domain.validation import (
    ID_MAX,
    SKILL_GROUP_NAME_MAX_LENGTH,
    TAG_MAX_LENGTH,
)


def str_enum[EnumT: StrEnum](enum_cls: type[EnumT]) -> Callable[[object], EnumT | None]:
    """Build a BeforeValidator coercing wire strings to a StrEnum member.

    ApiModel runs in strict mode, which rejects str→enum coercion; this
    narrows the boundary value first. Members pass through unchanged and
    ``None`` passes through for optional fields.
    """

    def _coerce(value: object) -> EnumT | None:
        if value is None or isinstance(value, enum_cls):
            return value
        return enum_cls(str(value))

    return _coerce


def iso_datetime(value: object) -> object:
    """BeforeValidator: accept ISO-8601 strings for strict datetime fields."""
    if value is None or isinstance(value, datetime):
        return value
    parsed = datetime.fromisoformat(str(value))
    offset = parsed.utcoffset()
    if offset is not None:
        try:
            # UTC wall time = local naive - offset; OverflowError means the
            # wire serializer's astimezone(UTC) would crash on this value.
            parsed.replace(tzinfo=None) - offset
        except OverflowError as exc:
            raise ValueError("datetime is out of the representable UTC range") from exc
    return parsed


def iso_date(value: object) -> object:
    """BeforeValidator: accept ISO-8601 date strings for strict date fields."""
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _coerce_integral_float(value: object) -> object:
    """JSON has a single number type: ``7.0`` is a valid integer on the wire.

    Strict-mode int fields would reject it; integral floats are narrowed to
    int here while non-integral floats and strings still fail validation.
    """
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


JsonInt = Annotated[int, BeforeValidator(_coerce_integral_float)]
# Optional variant: ``JsonInt | None`` makes Pydantic leak raw ``ge``/``le``
# keys into the JSON schema instead of ``minimum``/``maximum``, which contract
# fuzzers ignore. ``OptJsonInt`` keeps Field(ge/le) constraints schema-valid.
OptJsonInt = Annotated[int | None, BeforeValidator(_coerce_integral_float)]
# Bounded positive entity id for request bodies. ``Field`` must precede
# ``BeforeValidator`` in the metadata: the reverse order makes Pydantic emit
# raw ``ge``/``le`` keys instead of ``minimum``/``maximum``, which contract
# fuzzers ignore.
JsonId = Annotated[int, Field(ge=1, le=ID_MAX), BeforeValidator(_coerce_integral_float)]

# Mirrors ``domain.validation.TAG_PATTERN`` after lowercasing: the API
# normalizes case, so the documented pattern accepts either case but
# requires non-blank slug shape (blanks are rejected at the boundary).
TagSlug = Annotated[
    str,
    Field(min_length=1, max_length=TAG_MAX_LENGTH, pattern=r"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*$"),
]

# Same either-case slug rule as ``TagSlug`` for skill-group categories
# (``domain.validation.clean_skill_group_name`` lowercases before matching).
SkillGroupName = Annotated[
    str,
    Field(
        min_length=1,
        max_length=SKILL_GROUP_NAME_MAX_LENGTH,
        pattern=r"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*$",
    ),
]


def _to_camel(value: str) -> str:
    head, *tail = value.split("_")
    return head + "".join(part.capitalize() for part in tail)


def _to_utc_z(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class ApiModel(BaseModel):
    """Base for API payloads: strict, camelCase on the wire, domain-readable."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        from_attributes=True,
        populate_by_name=True,
        alias_generator=_to_camel,
    )

    @field_serializer("*")
    def _serialize_datetimes(self, value: object) -> object:
        if isinstance(value, datetime):
            return _to_utc_z(value)
        return value


class HealthResponse(ApiModel):
    status: Literal["ok"]
    timestamp: datetime


class ErrorDetail(ApiModel):
    location: list[str | int]
    message: str
    type: str


class ErrorBody(ApiModel):
    code: str
    message: str
    details: list[ErrorDetail] | None = None


class ErrorResponse(ApiModel):
    error: ErrorBody


_ERROR_DESCRIPTIONS = {
    400: "Malformed JSON body",
    401: "Missing or invalid API key",
    404: "Resource not found",
    409: "Conflict",
    413: "Payload too large",
    422: "Request validation failed",
    500: "Internal server error",
    502: "Upstream service unavailable",
    503: "Service unavailable",
}


def error_response_docs(*codes: int) -> dict[int | str, dict[str, object]]:
    """OpenAPI ``responses=`` fragment documenting the shared error envelope.

    Every route must declare the status codes it can actually emit so the
    generated OpenAPI (and contract fuzzers) see the full surface.
    """
    return {
        code: {"model": ErrorResponse, "description": _ERROR_DESCRIPTIONS[code]} for code in codes
    }

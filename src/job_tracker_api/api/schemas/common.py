"""Shared API schema primitives: camelCase aliases, UTC-Z datetimes, errors."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_serializer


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
    return datetime.fromisoformat(str(value))


def iso_date(value: object) -> object:
    """BeforeValidator: accept ISO-8601 date strings for strict date fields."""
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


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

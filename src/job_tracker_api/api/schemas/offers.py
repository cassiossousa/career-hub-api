"""Offer request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import ApiModel, iso_datetime, str_enum
from job_tracker_api.domain.job_types import MAX_SALARY_VALUE
from job_tracker_api.domain.offers import OFFER_NOTES_MAX_LENGTH, OfferStatus

_SALARY_FIELD = Field(default=None, ge=0, le=MAX_SALARY_VALUE)
_NOTES_FIELD = Field(default=None, max_length=OFFER_NOTES_MAX_LENGTH)
_STATUS_FIELD = BeforeValidator(str_enum(OfferStatus))
_DECIDED_AT_FIELD = BeforeValidator(iso_datetime)


class OfferCreate(ApiModel):
    # Domain uppercases then enforces ^[A-Z]{3}$ (ISO 4217 alpha-3);
    # declare the accepted letter set so generated fuzz data matches.
    currency: str = Field(min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")
    salary_min: int | None = _SALARY_FIELD
    salary_max: int | None = _SALARY_FIELD
    equity_notes: str | None = _NOTES_FIELD
    benefits_notes: str | None = _NOTES_FIELD
    status: Annotated[OfferStatus, _STATUS_FIELD] = OfferStatus.RECEIVED
    decided_at: Annotated[datetime | None, _DECIDED_AT_FIELD] = None
    notes: str | None = _NOTES_FIELD


class OfferPatch(ApiModel):
    currency: str | None = Field(default=None, min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")
    salary_min: int | None = _SALARY_FIELD
    salary_max: int | None = _SALARY_FIELD
    equity_notes: str | None = _NOTES_FIELD
    benefits_notes: str | None = _NOTES_FIELD
    status: Annotated[OfferStatus | None, _STATUS_FIELD] = None
    decided_at: Annotated[datetime | None, _DECIDED_AT_FIELD] = None
    notes: str | None = _NOTES_FIELD


class OfferResponse(ApiModel):
    id: int
    application_id: int
    status: OfferStatus
    currency: str
    salary_min: int | None
    salary_max: int | None
    equity_notes: str | None
    benefits_notes: str | None
    decided_at: datetime | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class OfferListResponse(ApiModel):
    offers: list[OfferResponse]
    total: int

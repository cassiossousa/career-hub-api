"""Offer routes: per-application records + cross-application comparison."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status

from job_tracker_api.api.dependencies import get_offer_service, require_api_key
from job_tracker_api.api.schemas import (
    OfferCreate,
    OfferListResponse,
    OfferPatch,
    OfferResponse,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.offers import (
    OfferDraft,
    OfferStatus,
)
from job_tracker_api.domain.offers import (
    OfferPatch as DomainOfferPatch,
)
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_OFFSET,
    MAX_PAGE_SIZE,
    ApplicationId,
    DomainValidationError,
    OfferId,
)
from job_tracker_api.services.offers import OfferService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

OfferServiceDep = Annotated[OfferService, Depends(get_offer_service)]

OfferIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
ApplicationIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]


def _blank_to_none(value: str | None) -> bool:
    """A provided blank string clears the field, same as explicit null."""
    return value is None or not value.strip()


def _offer_patch(body: OfferPatch) -> DomainOfferPatch:
    fields = body.model_fields_set
    return DomainOfferPatch(
        currency=body.currency if "currency" in fields else None,
        salary_min=(
            body.salary_min if "salary_min" in fields and body.salary_min is not None else None
        ),
        clear_salary_min="salary_min" in fields and body.salary_min is None,
        salary_max=(
            body.salary_max if "salary_max" in fields and body.salary_max is not None else None
        ),
        clear_salary_max="salary_max" in fields and body.salary_max is None,
        equity_notes=(
            body.equity_notes
            if "equity_notes" in fields and not _blank_to_none(body.equity_notes)
            else None
        ),
        clear_equity_notes=("equity_notes" in fields and _blank_to_none(body.equity_notes)),
        benefits_notes=(
            body.benefits_notes
            if "benefits_notes" in fields and not _blank_to_none(body.benefits_notes)
            else None
        ),
        clear_benefits_notes=("benefits_notes" in fields and _blank_to_none(body.benefits_notes)),
        status=body.status if "status" in fields else None,
        decided_at=body.decided_at if "decided_at" in fields else None,
        clear_decided_at="decided_at" in fields and body.decided_at is None,
        notes=body.notes if "notes" in fields and not _blank_to_none(body.notes) else None,
        clear_notes="notes" in fields and _blank_to_none(body.notes),
    )


def _require_aware(value: datetime | None, *, field: str) -> datetime | None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise DomainValidationError(f"{field} must be timezone-aware")
    return value


@router.get(
    "/api/applications/{application_id:int}/offers",
    response_model=OfferListResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def list_application_offers(
    application_id: ApplicationIdPath,
    service: OfferServiceDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> OfferListResponse:
    offers, total = service.list_for_application(
        ApplicationId(application_id), limit=limit, offset=offset
    )
    return OfferListResponse(
        offers=[OfferResponse.model_validate(o) for o in offers],
        total=total,
    )


# OpenAPI links let contract fuzzers (Schemathesis stateful phase) chain
# created resources into path-param operations instead of guessing IDs.
_OFFER_CREATE_LINKS = {
    "responses": {
        "201": {
            "links": {
                "GetOffer": {
                    "operationId": "get_offer_api_offers__offer_id__get",
                    "parameters": {"offer_id": "$response.body#/id"},
                },
                "UpdateOffer": {
                    "operationId": "update_offer_api_offers__offer_id__patch",
                    "parameters": {"offer_id": "$response.body#/id"},
                },
                "DeleteOffer": {
                    "operationId": "delete_offer_api_offers__offer_id__delete",
                    "parameters": {"offer_id": "$response.body#/id"},
                },
                "ListApplicationOffers": {
                    "operationId": (
                        "list_application_offers_api_applications__application_id__offers_get"
                    ),
                    "parameters": {"application_id": "$response.body#/applicationId"},
                },
            }
        }
    }
}


@router.post(
    "/api/applications/{application_id:int}/offers",
    status_code=status.HTTP_201_CREATED,
    response_model=OfferResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
    openapi_extra=_OFFER_CREATE_LINKS,
)
def create_offer(
    application_id: ApplicationIdPath, body: OfferCreate, service: OfferServiceDep
) -> OfferResponse:
    draft = OfferDraft(
        application_id=ApplicationId(application_id),
        currency=body.currency,
        salary_min=body.salary_min,
        salary_max=body.salary_max,
        equity_notes=body.equity_notes,
        benefits_notes=body.benefits_notes,
        status=body.status,
        decided_at=_require_aware(body.decided_at, field="decided_at"),
        notes=body.notes,
    )
    return OfferResponse.model_validate(service.create_offer(draft))


@router.get(
    "/api/offers",
    response_model=OfferListResponse,
    responses=error_response_docs(401, 422, 500),
)
def list_offers(
    service: OfferServiceDep,
    status_filter: Annotated[OfferStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> OfferListResponse:
    offers, total = service.list_all(status=status_filter, limit=limit, offset=offset)
    return OfferListResponse(
        offers=[OfferResponse.model_validate(o) for o in offers],
        total=total,
    )


@router.get(
    "/api/offers/{offer_id:int}",
    response_model=OfferResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_offer(offer_id: OfferIdPath, service: OfferServiceDep) -> OfferResponse:
    return OfferResponse.model_validate(service.get_offer(OfferId(offer_id)))


@router.patch(
    "/api/offers/{offer_id:int}",
    response_model=OfferResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
)
def update_offer(
    offer_id: OfferIdPath, body: OfferPatch, service: OfferServiceDep
) -> OfferResponse:
    patch = _offer_patch(body)
    return OfferResponse.model_validate(service.update_offer(OfferId(offer_id), patch))


@router.delete(
    "/api/offers/{offer_id:int}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_response_docs(401, 404, 422, 500),
)
def delete_offer(offer_id: OfferIdPath, service: OfferServiceDep) -> Response:
    service.delete_offer(OfferId(offer_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)

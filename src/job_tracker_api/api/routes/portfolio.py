"""Singleton portfolio endpoints: GET document map, PUT per-locale upsert."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from job_tracker_api.api.dependencies import get_portfolio_service, require_api_key
from job_tracker_api.api.schemas import (
    PortfolioDocument,
    PortfolioResponse,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.portfolio import (
    Portfolio,
    PortfolioContent,
    PortfolioFilters,
)
from job_tracker_api.services.portfolio import PortfolioService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

PortfolioServiceDep = Annotated[PortfolioService, Depends(get_portfolio_service)]


def _to_response(portfolio: Portfolio) -> PortfolioResponse:
    data = {
        "id": int(portfolio.id),
        "filters": portfolio.filters.to_dict(),
        "documents": {locale: content.to_dict() for locale, content in portfolio.documents.items()},
        "created_at": portfolio.created_at,
        "updated_at": portfolio.updated_at,
    }
    return PortfolioResponse.model_validate(data)


@router.get(
    "/api/portfolio",
    response_model=PortfolioResponse,
    responses=error_response_docs(401, 404, 500),
)
def get_portfolio(service: PortfolioServiceDep) -> PortfolioResponse:
    return _to_response(service.get_portfolio())


@router.put(
    "/api/portfolio",
    response_model=PortfolioResponse,
    responses=error_response_docs(400, 401, 413, 422, 500),
)
def put_portfolio(body: PortfolioDocument, service: PortfolioServiceDep) -> PortfolioResponse:
    content_data = body.model_dump(exclude={"locale", "filters"})
    content = PortfolioContent.from_dict(content_data)
    filters = (
        PortfolioFilters.from_dict(body.filters.model_dump()) if body.filters is not None else None
    )
    return _to_response(service.upsert_portfolio(body.locale, content, filters))

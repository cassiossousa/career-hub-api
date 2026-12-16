"""Profile-facts routes: canonical answers for employer application forms."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status

from job_tracker_api.api.dependencies import get_profile_fact_service, require_api_key
from job_tracker_api.api.schemas import (
    ProfileFactListResponse,
    ProfileFactResponse,
    ProfileFactUpsert,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.profile_facts import (
    FACT_KEY_MAX_LENGTH,
    FactCategory,
    ProfileFact,
    ProfileFactDraft,
)
from job_tracker_api.domain.validation import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_OFFSET,
    MAX_PAGE_SIZE,
)
from job_tracker_api.services.profile_facts import ProfileFactService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

ProfileFactServiceDep = Annotated[ProfileFactService, Depends(get_profile_fact_service)]
# Keys are normalized (strip + lowercase) before the slug check, so the
# documented pattern accepts either case — anything else is rejected.
FactKeyPath = Annotated[
    str,
    Path(
        min_length=1,
        max_length=FACT_KEY_MAX_LENGTH,
        pattern=r"^[A-Za-z][A-Za-z0-9_]*$",
    ),
]


# OpenAPI links let contract fuzzers (Schemathesis stateful phase) chain
# listed/upserted keys into the {key} operations.
def _fact_key_links(status_code: int, key_expression: str) -> dict[str, object]:
    params = {"key": key_expression}
    links = {
        "GetFact": "get_fact_api_facts__key__get",
        "UpsertFact": "upsert_fact_api_facts__key__put",
        "DeleteFact": "delete_fact_api_facts__key__delete",
    }
    return {
        "responses": {
            str(status_code): {
                "links": {
                    name: {"operationId": operation_id, "parameters": params}
                    for name, operation_id in links.items()
                }
            }
        }
    }


_FACT_LIST_LINKS = _fact_key_links(200, "$response.body#/facts/0/key")
_FACT_RESPONSE_LINKS = _fact_key_links(200, "$response.body#/key")


def _to_response(fact: ProfileFact) -> ProfileFactResponse:
    return ProfileFactResponse.model_validate(fact)


@router.get(
    "/api/facts",
    response_model=ProfileFactListResponse,
    responses=error_response_docs(401, 422, 500),
    openapi_extra=_FACT_LIST_LINKS,
)
def list_facts(
    service: ProfileFactServiceDep,
    category: Annotated[FactCategory | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> ProfileFactListResponse:
    facts, total = service.list_facts(category=category, limit=limit, offset=offset)
    return ProfileFactListResponse(
        facts=[_to_response(fact) for fact in facts],
        total=total,
    )


@router.get(
    "/api/facts/{key}",
    response_model=ProfileFactResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_fact(key: FactKeyPath, service: ProfileFactServiceDep) -> ProfileFactResponse:
    return _to_response(service.get_fact(key))


@router.put(
    "/api/facts/{key}",
    response_model=ProfileFactResponse,
    responses=error_response_docs(400, 401, 404, 413, 422, 500),
    openapi_extra=_FACT_RESPONSE_LINKS,
)
def upsert_fact(
    key: FactKeyPath, body: ProfileFactUpsert, service: ProfileFactServiceDep
) -> ProfileFactResponse:
    draft = ProfileFactDraft(
        key=key,
        category=body.category,
        value=body.value,
        sensitivity=body.sensitivity,
    )
    return _to_response(service.upsert_fact(draft))


@router.delete(
    "/api/facts/{key}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_response_docs(401, 404, 422, 500),
)
def delete_fact(key: FactKeyPath, service: ProfileFactServiceDep) -> Response:
    service.delete_fact(key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

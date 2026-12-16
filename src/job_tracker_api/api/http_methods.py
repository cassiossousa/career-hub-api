"""405 ``Allow``-header resolution across included routers."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from fastapi import Request, status
from starlette.exceptions import HTTPException as StarletteHTTPException


def iter_app_routes(routes: Iterable[object]) -> Iterator[object]:
    """Yield routes, descending into included routers (`original_router`)."""
    for route in routes:
        yield route
        nested = getattr(route, "original_router", None)
        if nested is not None:
            yield from iter_app_routes(getattr(nested, "routes", []))
        sub = getattr(route, "routes", None)
        if sub:
            yield from iter_app_routes(sub)


def candidate_routes(routes: list[object], path: str) -> list[object]:
    # Literal paths win: "/api/jobs/stats" must not inherit methods from the
    # "{job_id}" template even though its regex also matches "stats".
    literal = [r for r in routes if getattr(r, "path", None) == path]
    if literal:
        return literal
    return [
        r for r in routes if (rx := getattr(r, "path_regex", None)) is not None and rx.match(path)
    ]


def route_methods(routes: list[object]) -> set[str]:
    methods: set[str] = set()
    for route in routes:
        methods.update(getattr(route, "methods", None) or set())
    methods.discard("HEAD")  # implicit on GET routes
    return methods


def allowed_methods(request: Request) -> str | None:
    """Union of HTTP methods across all routes matching the request path.

    Starlette's 405 `Allow` header only reflects the first partially-matching
    route when a path hosts several methods, so `Allow` can be incomplete.
    Recompute it from the app's route table instead.
    """
    routes = [
        route
        for route in iter_app_routes(getattr(request.app, "routes", []))
        if getattr(route, "path", None) is not None
    ]
    methods = route_methods(candidate_routes(routes, request.url.path))
    return ", ".join(sorted(methods)) or None


def response_headers(request: Request, exc: StarletteHTTPException) -> dict[str, str] | None:
    headers = dict(exc.headers) if exc.headers else {}
    if exc.status_code == status.HTTP_405_METHOD_NOT_ALLOWED:
        allowed = allowed_methods(request)
        if allowed:
            headers["allow"] = allowed
    return headers or None

"""Unit tests for 405 Allow-header resolution (api/http_methods)."""

from __future__ import annotations

import re
from types import SimpleNamespace

from fastapi import Request
from starlette.exceptions import HTTPException as StarletteHTTPException

from job_tracker_api.api import http_methods


def _route(path: str, methods: set[str], regex: str | None = None) -> object:
    return SimpleNamespace(
        path=path,
        path_regex=re.compile(regex) if regex else None,
        methods=methods,
    )


def _request(path: str, method: str = "POST", routes: list[object] | None = None) -> Request:
    app = SimpleNamespace(routes=routes or [])
    return Request(
        {
            "type": "http",
            "method": method,
            "path": path,
            "headers": [],
            "app": app,
        }
    )


class TestIterAppRoutes:
    def test_descends_into_included_router(self) -> None:
        inner = _route("/api/jobs", {"GET"})
        outer = SimpleNamespace(original_router=SimpleNamespace(routes=[inner]))
        found = list(http_methods.iter_app_routes([outer]))
        assert inner in found

    def test_descends_into_nested_routes_attr(self) -> None:
        child = _route("/api/x", {"GET"})
        parent = SimpleNamespace(routes=[child])
        found = list(http_methods.iter_app_routes([parent]))
        assert child in found


class TestCandidateRoutes:
    def test_literal_path_wins_over_template(self) -> None:
        literal = _route("/api/jobs/stats", {"GET"})
        template = _route("/api/jobs/{job_id}", {"PATCH"}, regex=r"^/api/jobs/(?P<job_id>[^/]+)$")
        found = http_methods.candidate_routes([template, literal], "/api/jobs/stats")
        assert found == [literal]

    def test_template_matches_when_no_literal(self) -> None:
        template = _route(
            "/api/jobs/{job_id}", {"GET", "PATCH"}, regex=r"^/api/jobs/(?P<job_id>[^/]+)$"
        )
        found = http_methods.candidate_routes([template], "/api/jobs/42")
        assert found == [template]


class TestRouteMethods:
    def test_unions_methods_and_drops_head(self) -> None:
        routes = [_route("/a", {"GET", "HEAD"}), _route("/a", {"POST"})]
        assert http_methods.route_methods(routes) == {"GET", "POST"}

    def test_empty_when_no_methods(self) -> None:
        assert http_methods.route_methods([SimpleNamespace()]) == set()


class TestAllowedMethods:
    def test_unions_methods_across_matching_routes(self) -> None:
        routes = [
            _route("/api/jobs", {"GET"}),
            _route("/api/jobs", {"POST"}),
            _route("/api/jobs/{job_id}", {"PATCH"}, regex=r"^/api/jobs/(?P<job_id>[^/]+)$"),
        ]
        request = _request("/api/jobs", routes=routes)
        assert http_methods.allowed_methods(request) == "GET, POST"

    def test_returns_none_when_no_route_matches(self) -> None:
        assert http_methods.allowed_methods(_request("/nope")) is None


class TestResponseHeaders:
    def test_405_gets_computed_allow_header(self) -> None:
        routes = [_route("/api/jobs", {"GET"})]
        request = _request("/api/jobs", method="DELETE", routes=routes)
        exc = StarletteHTTPException(status_code=405)
        headers = http_methods.response_headers(request, exc)
        assert headers is not None
        assert headers["allow"] == "GET"

    def test_non_405_keeps_existing_headers(self) -> None:
        request = _request("/x")
        exc = StarletteHTTPException(status_code=404, headers={"x-trace": "1"})
        headers = http_methods.response_headers(request, exc)
        assert headers == {"x-trace": "1"}

    def test_empty_headers_stay_none(self) -> None:
        request = _request("/x")
        exc = StarletteHTTPException(status_code=400)
        assert http_methods.response_headers(request, exc) is None

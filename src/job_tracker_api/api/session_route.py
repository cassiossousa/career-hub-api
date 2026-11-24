"""APIRoute that commits the request-scoped session before the response leaves.

FastAPI >= 0.118 runs yield-dependency exit code *after* the response is
sent, so a commit in ``get_db_session``'s teardown races fast follow-up
reads (Schemathesis ST302: create -> immediate GET/PATCH 404). Committing
here — after the endpoint returns, before the response reaches the client —
preserves read-your-writes semantics. See ADR 0007.
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine

from fastapi import Request, Response
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool


class SessionCommitRoute(APIRoute):
    """Commit ``request.state.db_session`` after a successful endpoint call."""

    # Coroutine[object, object, ...] is assignable to the parent's
    # Coroutine[Any, Any, ...] without writing an explicit `Any`.
    def get_route_handler(self) -> Callable[[Request], Coroutine[object, object, Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            response = await original(request)
            session = getattr(request.state, "db_session", None)
            if session is not None:
                await run_in_threadpool(session.commit)
            return response

        return handler

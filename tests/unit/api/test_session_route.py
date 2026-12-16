"""SessionCommitRoute wiring: the request-scoped session is committed before
the response is produced, closing the FastAPI >=0.118 yield-teardown race
(Schemathesis ST302)."""

from unittest.mock import Mock

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.testclient import TestClient

from job_tracker_api.api.session_route import SessionCommitRoute

_INSTALLED: list[Mock] = []


def _recording_session_dep(request: Request) -> None:
    session = Mock(name="session")
    _INSTALLED.append(session)
    request.state.db_session = session


def _build_app() -> FastAPI:
    app = FastAPI()
    router = APIRouter(route_class=SessionCommitRoute)

    @router.get("/probe", dependencies=[Depends(_recording_session_dep)])
    def probe() -> dict[str, bool]:
        return {"ok": True}

    @router.get("/no-session")
    def no_session() -> dict[str, bool]:
        return {"ok": True}

    app.include_router(router)
    return app


def test_route_commits_state_session() -> None:
    _INSTALLED.clear()
    client = TestClient(_build_app())
    assert client.get("/probe").status_code == 200
    assert len(_INSTALLED) == 1
    _INSTALLED[0].commit.assert_called_once_with()


def test_route_without_session_is_fine() -> None:
    client = TestClient(_build_app())
    assert client.get("/no-session").status_code == 200

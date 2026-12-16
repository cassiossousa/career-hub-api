"""Contract tests for the apply-run response wire shape."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import create_application, enqueue_apply


def test_run_response_wire_shape(api_client: TestClient, auth_headers: dict[str, str]) -> None:
    app = create_application(api_client, auth_headers)
    run = enqueue_apply(api_client, auth_headers, app["id"])
    expected = {
        "id",
        "applicationId",
        "jobId",
        "status",
        "provider",
        "attempt",
        "formFields",
        "proposedAnswers",
        "result",
        "artifacts",
        "error",
        "createdAt",
        "updatedAt",
        "submittedAt",
    }
    assert set(run) == expected
    assert (run["result"], run["error"], run["submittedAt"]) == (None, None, None)

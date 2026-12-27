"""Integration tests: browser-extension fill lifecycle against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Connection

from job_tracker_api.domain.apply_fill import FillFieldReport, FillReport
from job_tracker_api.domain.apply_runs import (
    ApplyReviewAction,
    ApplyRun,
    ApplyRunConflictError,
    ApplyRunStatus,
)
from job_tracker_api.domain.validation import ApplicationId
from tests.integration.apply_harness import WorkerHarness, seed_apply_application
from tests.integration.conftest import QueryCounter

pytestmark = pytest.mark.integration


def _seed_fill_facts(client: TestClient, auth_headers: dict[str, str]) -> None:
    client.put(
        "/api/facts/email",
        json={"category": "contact", "value": "ada@example.com"},
        headers=auth_headers,
    )
    client.put(
        "/api/facts/work_authorization",
        json={"category": "work_authorization", "value": "Yes"},
        headers=auth_headers,
    )


def _assert_fill_report(run: ApplyRun) -> None:
    result = run.result or {}
    stored_report = result["fillReport"]
    assert isinstance(stored_report, dict)
    assert stored_report["pageCount"] == 2


def _assert_manual_submit(harness: WorkerHarness, app_id: ApplicationId, filled: ApplyRun) -> None:
    # A filled run still blocks a second enqueue for the application.
    with pytest.raises(ApplyRunConflictError):
        harness.service.enqueue(app_id)

    submitted = harness.service.review(
        filled.id, action=ApplyReviewAction.MARK_SUBMITTED, answers=None
    )
    assert submitted.status is ApplyRunStatus.SUBMITTED
    assert submitted.result is not None
    assert submitted.result["submittedBy"] == "manual"
    # The fill report survives the terminal transition.
    assert "fillReport" in submitted.result


class TestApplyFillLifecycle:
    """review -> awaiting_fill -> claim -> report -> filled -> mark_submitted."""

    def test_full_fill_lifecycle(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        db_connection: tuple[Connection, QueryCounter],
    ) -> None:
        app_id = seed_apply_application(
            integration_client,
            auth_headers,
            "https://acme.vagas.solides.com.br/vaga/952113",
        )
        _seed_fill_facts(integration_client, auth_headers)

        h = WorkerHarness(db_connection[0])
        h.service.enqueue(app_id)
        inspected = h.processor.inspect_next()
        assert inspected is not None
        assert inspected.status is ApplyRunStatus.READY_FOR_REVIEW
        # Sólides is detected but has no server-side form inspection —
        # the run falls back to the generic checklist for review.
        assert inspected.provider.value == "solides"

        awaiting = h.service.review(
            inspected.id, action=ApplyReviewAction.FILL_WITH_EXTENSION, answers=None
        )
        assert awaiting.status is ApplyRunStatus.AWAITING_FILL

        plan = h.fill.fill_plan(awaiting.id)
        assert plan.apply_url == ("https://perfil.vagas.solides.com.br/curriculo?vacancyId=952113")
        assert plan.slots["email"] == "ada@example.com"

        claimed = h.fill.claim(awaiting.id)
        assert claimed.run.status is ApplyRunStatus.FILLING

        progress = h.fill.report(
            awaiting.id,
            FillReport(
                filled=(FillFieldReport(key="email", label="Email"),),
                missed=(FillFieldReport(key="q9", label="Referral code", reason="unknown"),),
                page_count=2,
            ),
        )
        assert progress.status is ApplyRunStatus.FILLING
        _assert_fill_report(progress)

        filled = h.fill.report(awaiting.id, FillReport(done=True))
        assert filled.status is ApplyRunStatus.FILLED

        _assert_manual_submit(h, app_id, filled)

    def test_claim_directly_from_queued(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        db_connection: tuple[Connection, QueryCounter],
    ) -> None:
        """The extension claims a fill without waiting for inspection:
        ``queued -> filling`` is a legal edge and the plan still resolves."""
        app_id = seed_apply_application(
            integration_client,
            auth_headers,
            "https://acme.vagas.solides.com.br/vaga/970442",
        )
        h = WorkerHarness(db_connection[0])
        queued = h.service.enqueue(app_id)
        assert queued.status is ApplyRunStatus.QUEUED

        claimed = h.fill.claim(queued.id)
        assert claimed.run.status is ApplyRunStatus.FILLING
        assert claimed.apply_url == (
            "https://perfil.vagas.solides.com.br/curriculo?vacancyId=970442"
        )

        filled = h.fill.report(queued.id, FillReport(done=True))
        assert filled.status is ApplyRunStatus.FILLED

    def test_blocker_parks_run_at_needs_human(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        db_connection: tuple[Connection, QueryCounter],
    ) -> None:
        app_id = seed_apply_application(
            integration_client,
            auth_headers,
            "https://acme.vagas.solides.com.br/vaga/1",
        )
        h = WorkerHarness(db_connection[0])
        h.service.enqueue(app_id)
        inspected = h.processor.inspect_next()
        assert inspected is not None
        # Generic checklist fields are all optional — fill can be requested.
        awaiting = h.service.review(
            inspected.id, action=ApplyReviewAction.FILL_WITH_EXTENSION, answers=None
        )
        h.fill.claim(awaiting.id)
        blocked = h.fill.report(awaiting.id, FillReport(blocker="login wall"))
        assert blocked.status is ApplyRunStatus.NEEDS_HUMAN
        assert blocked.error == "login wall"

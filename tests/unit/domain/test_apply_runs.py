"""Unit tests for the apply-run state machine and provider detection."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from job_tracker_api.domain.apply_forms import ApplyProvider, detect_provider
from job_tracker_api.domain.apply_runs import (
    ApplyRun,
    ApplyRunDraft,
    ApplyRunStatus,
    InvalidApplyRunTransitionError,
    can_transition,
    is_active_status,
    require_transition,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    ApplyRunId,
    DomainValidationError,
    JobId,
)

NOW = datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)


def _run(status: ApplyRunStatus = ApplyRunStatus.QUEUED) -> ApplyRun:
    return ApplyRun(
        id=ApplyRunId(1),
        application_id=ApplicationId(2),
        job_id=JobId(3),
        status=status,
        provider=ApplyProvider.GREENHOUSE,
        created_at=NOW,
        updated_at=NOW,
    )


class TestTransitions:
    def test_happy_path_edges(self) -> None:
        assert can_transition(ApplyRunStatus.QUEUED, ApplyRunStatus.INSPECTING)
        assert can_transition(ApplyRunStatus.INSPECTING, ApplyRunStatus.READY_FOR_REVIEW)
        assert can_transition(ApplyRunStatus.READY_FOR_REVIEW, ApplyRunStatus.APPROVED)
        assert can_transition(ApplyRunStatus.APPROVED, ApplyRunStatus.SUBMITTED)
        assert can_transition(ApplyRunStatus.APPROVED, ApplyRunStatus.SKIPPED)

    def test_extension_fill_edges(self) -> None:
        assert can_transition(ApplyRunStatus.READY_FOR_REVIEW, ApplyRunStatus.AWAITING_FILL)
        assert can_transition(ApplyRunStatus.NEEDS_HUMAN, ApplyRunStatus.AWAITING_FILL)
        # The extension may claim a fill directly from any fillable status;
        # the inspection/review pipeline is not a prerequisite (Sólides has
        # no server-side inspector anyway).
        assert can_transition(ApplyRunStatus.QUEUED, ApplyRunStatus.FILLING)
        assert can_transition(ApplyRunStatus.READY_FOR_REVIEW, ApplyRunStatus.FILLING)
        assert can_transition(ApplyRunStatus.NEEDS_HUMAN, ApplyRunStatus.FILLING)
        assert can_transition(ApplyRunStatus.AWAITING_FILL, ApplyRunStatus.FILLING)
        assert can_transition(ApplyRunStatus.FILLING, ApplyRunStatus.FILLED)
        assert can_transition(ApplyRunStatus.FILLING, ApplyRunStatus.NEEDS_HUMAN)
        assert can_transition(ApplyRunStatus.FILLING, ApplyRunStatus.FAILED)
        assert can_transition(ApplyRunStatus.FILLED, ApplyRunStatus.SUBMITTED)
        assert can_transition(ApplyRunStatus.FILLED, ApplyRunStatus.NEEDS_HUMAN)
        assert can_transition(ApplyRunStatus.FILLED, ApplyRunStatus.SKIPPED)

    def test_extension_fill_illegal_edges(self) -> None:
        assert not can_transition(ApplyRunStatus.AWAITING_FILL, ApplyRunStatus.FILLED)
        assert not can_transition(ApplyRunStatus.FILLING, ApplyRunStatus.SUBMITTED)
        assert not can_transition(ApplyRunStatus.FILLED, ApplyRunStatus.FILLING)
        assert not can_transition(ApplyRunStatus.FILLED, ApplyRunStatus.QUEUED)
        assert not can_transition(ApplyRunStatus.APPROVED, ApplyRunStatus.FILLING)
        assert not can_transition(ApplyRunStatus.INSPECTING, ApplyRunStatus.FILLING)
        assert not can_transition(ApplyRunStatus.QUEUED, ApplyRunStatus.FILLED)

    def test_illegal_edges_rejected(self) -> None:
        assert not can_transition(ApplyRunStatus.QUEUED, ApplyRunStatus.APPROVED)
        assert not can_transition(ApplyRunStatus.SUBMITTED, ApplyRunStatus.QUEUED)
        assert not can_transition(ApplyRunStatus.SKIPPED, ApplyRunStatus.QUEUED)
        assert not can_transition(ApplyRunStatus.APPROVED, ApplyRunStatus.QUEUED)
        assert not can_transition(ApplyRunStatus.APPROVED, ApplyRunStatus.INSPECTING)
        with pytest.raises(InvalidApplyRunTransitionError):
            require_transition(ApplyRunStatus.SUBMITTED, ApplyRunStatus.QUEUED)

    def test_recovery_edges(self) -> None:
        assert can_transition(ApplyRunStatus.FAILED, ApplyRunStatus.QUEUED)
        assert can_transition(ApplyRunStatus.NEEDS_HUMAN, ApplyRunStatus.QUEUED)
        assert can_transition(ApplyRunStatus.NEEDS_HUMAN, ApplyRunStatus.READY_FOR_REVIEW)
        assert can_transition(ApplyRunStatus.NEEDS_HUMAN, ApplyRunStatus.SKIPPED)

    def test_active_statuses(self) -> None:
        for status in (
            ApplyRunStatus.QUEUED,
            ApplyRunStatus.INSPECTING,
            ApplyRunStatus.READY_FOR_REVIEW,
            ApplyRunStatus.APPROVED,
            ApplyRunStatus.AWAITING_FILL,
            ApplyRunStatus.FILLING,
            ApplyRunStatus.FILLED,
            ApplyRunStatus.NEEDS_HUMAN,
        ):
            assert is_active_status(status)
        for status in (ApplyRunStatus.SUBMITTED, ApplyRunStatus.FAILED, ApplyRunStatus.SKIPPED):
            assert not is_active_status(status)


class TestDetectProvider:
    @pytest.mark.parametrize(
        ("url", "expected"),
        [
            ("https://boards.greenhouse.io/acme/jobs/123", ApplyProvider.GREENHOUSE),
            ("https://job-boards.greenhouse.io/acme/jobs/123", ApplyProvider.GREENHOUSE),
            ("https://boards.eu.greenhouse.io/acme/jobs/123", ApplyProvider.GREENHOUSE),
            ("https://jobs.lever.co/acme/123", ApplyProvider.LEVER),
            ("https://jobs.ashbyhq.com/acme/123", ApplyProvider.ASHBY),
            ("https://apply.workable.com/acme/j/123", ApplyProvider.WORKABLE),
            ("https://jobs.smartrecruiters.com/acme/123", ApplyProvider.SMARTRECRUITERS),
            (
                "https://acme.vagas.solides.com.br/vaga/952113",
                ApplyProvider.SOLIDES,
            ),
            (
                "https://perfil.vagas.solides.com.br/curriculo?vacancyId=952113",
                ApplyProvider.SOLIDES,
            ),
            ("https://acme.com/careers/123", ApplyProvider.UNKNOWN),
            ("not-a-url", ApplyProvider.UNKNOWN),
        ],
    )
    def test_detection(self, url: str, expected: ApplyProvider) -> None:
        assert detect_provider(url) is expected


class TestApplyRunEntity:
    def test_naive_timestamp_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            ApplyRun(
                id=ApplyRunId(1),
                application_id=ApplicationId(1),
                job_id=JobId(1),
                status=ApplyRunStatus.QUEUED,
                provider=ApplyProvider.UNKNOWN,
                created_at=datetime(2025, 1, 1),  # noqa: DTZ001 - intentionally naive
                updated_at=NOW,
            )

    def test_negative_attempt_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            ApplyRun(
                id=ApplyRunId(1),
                application_id=ApplicationId(1),
                job_id=JobId(1),
                status=ApplyRunStatus.QUEUED,
                provider=ApplyProvider.UNKNOWN,
                created_at=NOW,
                updated_at=NOW,
                attempt=-1,
            )

    def test_draft_validates_ids(self) -> None:
        with pytest.raises(DomainValidationError):
            ApplyRunDraft(application_id=ApplicationId(0), job_id=JobId(1))
        with pytest.raises(DomainValidationError):
            ApplyRunDraft(application_id=ApplicationId(1), job_id=JobId(-3))

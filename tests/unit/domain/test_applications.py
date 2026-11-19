"""Application domain invariant tests."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from job_tracker_api.domain import applications as app_domain
from job_tracker_api.domain import validation as val


class TestApplicationDomain:
    def test_draft_defaults_and_validation(self) -> None:
        draft = app_domain.ApplicationDraft(job_id=val.JobId(1))
        assert draft.status is app_domain.ApplicationStatus.SAVED
        assert draft.notes is None
        with pytest.raises(val.DomainValidationError):
            app_domain.ApplicationDraft(job_id=val.JobId(1), notes="x" * 2001)
        with pytest.raises(ValueError, match="not a valid"):
            app_domain.ApplicationStatus("bogus")

    def test_patch_validation(self) -> None:
        patch = app_domain.ApplicationPatch(
            status=app_domain.ApplicationStatus.INTERVIEW, notes="call scheduled"
        )
        assert patch.status is app_domain.ApplicationStatus.INTERVIEW
        with pytest.raises(val.DomainValidationError):
            app_domain.ApplicationPatch(notes="x" * 2001)

    def test_entity_requires_aware_datetimes(self) -> None:
        with pytest.raises(val.DomainValidationError):
            app_domain.Application(
                id=val.ApplicationId(1),
                job_id=val.JobId(2),
                portfolio_id=val.PortfolioId(3),
                status=app_domain.ApplicationStatus.SAVED,
                notes=None,
                applied_at=None,
                status_changed_at=datetime(2025, 1, 1),  # noqa: DTZ001
                created_at=datetime(2025, 1, 1, tzinfo=UTC),
            )

    def test_filter_coerces_status(self) -> None:
        f = app_domain.ApplicationFilter(status=app_domain.ApplicationStatus.OFFER)
        assert f.status is app_domain.ApplicationStatus.OFFER

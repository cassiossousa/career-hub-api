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
                updated_at=datetime(2025, 1, 1, tzinfo=UTC),
            )

    def test_filter_coerces_status(self) -> None:
        f = app_domain.ApplicationFilter(status=app_domain.ApplicationStatus.OFFER)
        assert f.status is app_domain.ApplicationStatus.OFFER

    def test_draft_normalizes_tags(self) -> None:
        draft = app_domain.ApplicationDraft(
            job_id=val.JobId(1), tags=("Backend", " remote-ok ", "backend", "fintech")
        )
        assert draft.tags == ("backend", "fintech", "remote-ok")

    def test_draft_rejects_invalid_tags(self) -> None:
        with pytest.raises(val.DomainValidationError):
            app_domain.ApplicationDraft(job_id=val.JobId(1), tags=("Has Space",))
        with pytest.raises(val.DomainValidationError):
            app_domain.ApplicationDraft(job_id=val.JobId(1), tags=("x" * 41,))
        with pytest.raises(val.DomainValidationError):
            app_domain.ApplicationDraft(job_id=val.JobId(1), tags=tuple(f"t{i}" for i in range(21)))

    def test_patch_follow_up_requires_aware_datetime(self) -> None:
        with pytest.raises(val.DomainValidationError):
            app_domain.ApplicationPatch(follow_up_at=datetime(2025, 1, 1))  # noqa: DTZ001
        patch = app_domain.ApplicationPatch(follow_up_at=datetime(2025, 1, 1, tzinfo=UTC))
        assert patch.follow_up_at is not None
        with pytest.raises(val.DomainValidationError):
            app_domain.ApplicationPatch(
                follow_up_at=datetime(2025, 1, 1, tzinfo=UTC), clear_follow_up=True
            )

    def test_entity_normalizes_tags_and_validates_follow_up(self) -> None:
        app = app_domain.Application(
            id=val.ApplicationId(1),
            job_id=val.JobId(2),
            portfolio_id=val.PortfolioId(3),
            status=app_domain.ApplicationStatus.SAVED,
            notes=None,
            applied_at=None,
            status_changed_at=datetime(2025, 1, 1, tzinfo=UTC),
            created_at=datetime(2025, 1, 1, tzinfo=UTC),
            updated_at=datetime(2025, 1, 1, tzinfo=UTC),
            tags=("Zulu", "alpha", "zulu"),
        )
        assert app.tags == ("alpha", "zulu")
        with pytest.raises(val.DomainValidationError):
            app_domain.Application(
                id=val.ApplicationId(1),
                job_id=val.JobId(2),
                portfolio_id=val.PortfolioId(3),
                status=app_domain.ApplicationStatus.SAVED,
                notes=None,
                applied_at=None,
                status_changed_at=datetime(2025, 1, 1, tzinfo=UTC),
                created_at=datetime(2025, 1, 1, tzinfo=UTC),
                updated_at=datetime(2025, 1, 1, tzinfo=UTC),
                follow_up_at=datetime(2025, 1, 1),  # noqa: DTZ001
            )

    def test_filter_coerces_tag_and_follow_up(self) -> None:
        f = app_domain.ApplicationFilter(
            tag=" Backend ", follow_up=app_domain.ApplicationFollowUpFilter.DUE
        )
        assert f.tag == "backend"
        assert f.follow_up is app_domain.ApplicationFollowUpFilter.DUE
        with pytest.raises(val.DomainValidationError):
            app_domain.ApplicationFilter(tag="not a slug")

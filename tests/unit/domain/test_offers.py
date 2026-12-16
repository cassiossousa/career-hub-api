"""Unit tests for offer domain validation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from job_tracker_api.domain.offers import OfferDraft, OfferPatch
from job_tracker_api.domain.validation import ApplicationId, DomainValidationError


def _draft(
    *,
    currency: str = "brl",
    salary_min: int | None = None,
    salary_max: int | None = None,
    decided_at: datetime | None = None,
) -> OfferDraft:
    return OfferDraft(
        application_id=ApplicationId(1),
        currency=currency,
        salary_min=salary_min,
        salary_max=salary_max,
        decided_at=decided_at,
    )


class TestOfferDraft:
    def test_currency_normalized(self) -> None:
        offer = _draft(currency=" usd ")
        assert offer.currency == "USD"

    @pytest.mark.parametrize("currency", ["US", "USDD", "12$"])
    def test_rejects_bad_currency(self, currency: str) -> None:
        with pytest.raises(DomainValidationError):
            _draft(currency=currency)

    def test_rejects_min_above_max(self) -> None:
        with pytest.raises(DomainValidationError):
            _draft(salary_min=200_000, salary_max=100_000)

    def test_rejects_negative_salary(self) -> None:
        with pytest.raises(DomainValidationError):
            _draft(salary_min=-1)

    def test_rejects_naive_decided_at(self) -> None:
        with pytest.raises(DomainValidationError):
            _draft(decided_at=datetime(2026, 1, 1))  # noqa: DTZ001

    def test_accepts_aware_decided_at(self) -> None:
        offer = _draft(decided_at=datetime(2026, 1, 1, tzinfo=UTC))
        assert offer.decided_at is not None

    def test_future_decided_at_allowed(self) -> None:
        future = datetime.now(UTC) + timedelta(days=30)
        assert _draft(decided_at=future).decided_at == future


class TestOfferPatch:
    def test_clear_conflict_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            OfferPatch(clear_notes=True, notes="x")

    def test_clear_flags_valid(self) -> None:
        patch = OfferPatch(clear_salary_min=True, clear_decided_at=True)
        assert patch.clear_salary_min is True

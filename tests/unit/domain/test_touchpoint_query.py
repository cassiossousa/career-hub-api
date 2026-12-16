"""TouchpointQuery domain invariant tests."""

from __future__ import annotations

from datetime import date

import pytest

from job_tracker_api.domain import touchpoints as ia
from job_tracker_api.domain import validation as val
from job_tracker_api.domain.touchpoint_query import TouchpointQuery


class TestTouchpointQuery:
    def test_defaults(self) -> None:
        query = TouchpointQuery()
        assert query.sort is ia.TouchpointSort.OCCURRED_DESC
        assert query.limit == 50
        assert query.offset == 0

    def test_date_range_order_enforced(self) -> None:
        with pytest.raises(
            val.DomainValidationError, match=r"^occurred_from must not be after occurred_to$"
        ):
            TouchpointQuery(occurred_from=date(2026, 2, 1), occurred_to=date(2026, 1, 1))

    def test_q_bounded(self) -> None:
        with pytest.raises(val.DomainValidationError, match=r"^q must be at most"):
            TouchpointQuery(q="x" * 201)
        assert TouchpointQuery(q="  acme ").q == "acme"

    def test_sort_ascending(self) -> None:
        query = TouchpointQuery(sort=ia.TouchpointSort.OCCURRED_ASC)
        assert query.sort is ia.TouchpointSort.OCCURRED_ASC

    def test_enum_filters_accepted(self) -> None:
        query = TouchpointQuery(
            kind=ia.TouchpointKind.INTERVIEW,
            channel=ia.TouchpointChannel.EMAIL,
            outcome=ia.TouchpointOutcome.POSITIVE,
        )
        assert query.kind is ia.TouchpointKind.INTERVIEW
        assert query.channel is ia.TouchpointChannel.EMAIL
        assert query.outcome is ia.TouchpointOutcome.POSITIVE

    def test_occurred_range_accepted_when_ordered(self) -> None:
        query = TouchpointQuery(occurred_from=date(2026, 1, 1), occurred_to=date(2026, 1, 31))
        assert query.occurred_from == date(2026, 1, 1)
        assert query.occurred_to == date(2026, 1, 31)

    def test_q_accepts_max_length_boundary(self) -> None:
        assert TouchpointQuery(q="x" * 200).q == "x" * 200

    def test_q_empty_rejected(self) -> None:
        with pytest.raises(val.DomainValidationError, match=r"^q is required$"):
            TouchpointQuery(q="")
        with pytest.raises(val.DomainValidationError, match=r"^q is required$"):
            TouchpointQuery(q="   ")

    def test_same_day_range_accepted(self) -> None:
        query = TouchpointQuery(occurred_from=date(2026, 1, 1), occurred_to=date(2026, 1, 1))
        assert query.occurred_from == query.occurred_to

    def test_enum_fields_coerce_strings(self) -> None:
        query = TouchpointQuery()
        object.__setattr__(query, "kind", "interview")
        object.__setattr__(query, "channel", "email")
        object.__setattr__(query, "outcome", "positive")
        object.__setattr__(query, "sort", "occurred_asc")
        TouchpointQuery.__post_init__(query)
        assert query.kind is ia.TouchpointKind.INTERVIEW
        assert query.channel is ia.TouchpointChannel.EMAIL
        assert query.outcome is ia.TouchpointOutcome.POSITIVE
        assert query.sort is ia.TouchpointSort.OCCURRED_ASC

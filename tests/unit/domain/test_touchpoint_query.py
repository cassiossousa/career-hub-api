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
        with pytest.raises(val.DomainValidationError, match="occurred_from"):
            TouchpointQuery(occurred_from=date(2026, 2, 1), occurred_to=date(2026, 1, 1))

    def test_q_bounded(self) -> None:
        with pytest.raises(val.DomainValidationError, match="at most"):
            TouchpointQuery(q="x" * 201)
        assert TouchpointQuery(q="  acme ").q == "acme"

    def test_sort_ascending(self) -> None:
        query = TouchpointQuery(sort=ia.TouchpointSort.OCCURRED_ASC)
        assert query.sort is ia.TouchpointSort.OCCURRED_ASC

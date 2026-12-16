"""TouchpointService read-side tests: calendar feed and filtered lists."""

from __future__ import annotations

from datetime import UTC, date, datetime

from job_tracker_api.domain.contacts import ContactDraft
from job_tracker_api.domain.touchpoint_query import TouchpointQuery
from job_tracker_api.domain.touchpoints import TouchpointDraft, TouchpointKind

from .touchpoints_helpers import ON, _application, _service


class TestCalendarItems:
    def test_timed_and_all_day_items(self) -> None:
        service, _, contacts, _, _ = _service()
        contact = contacts.add(ContactDraft(name="Jane Doe"))
        timed = service.create_touchpoint(
            TouchpointDraft(
                occurred_on=ON,
                occurred_at=datetime(2026, 1, 10, 14, 30, tzinfo=UTC),
                kind=TouchpointKind.INTERVIEW,
                role="Backend Engineer",
                company="Acme",
            )
        )
        all_day = service.create_touchpoint(
            TouchpointDraft(
                occurred_on=date(2026, 1, 12),
                kind=TouchpointKind.CONVERSATION,
                contact_id=contact.id,
            )
        )

        items = service.calendar_items(
            datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 2, 1, tzinfo=UTC)
        )
        assert len(items) == 2
        by_uid = {i.uid: i for i in items}

        timed_item = by_uid[f"touchpoint-{int(timed.id)}@job-tracker"]
        assert timed_item.all_day is False
        assert timed_item.dtstart == datetime(2026, 1, 10, 14, 30, tzinfo=UTC)
        assert timed_item.summary == "Interview: Backend Engineer"

        day_item = by_uid[f"touchpoint-{int(all_day.id)}@job-tracker"]
        assert day_item.all_day is True
        assert day_item.dtstart.date() == date(2026, 1, 12)
        assert day_item.summary == "Conversation: Jane Doe"

    def test_out_of_range_excluded(self) -> None:
        service, _, _, _, _ = _service()
        service.create_touchpoint(TouchpointDraft(occurred_on=ON))
        items = service.calendar_items(
            datetime(2026, 3, 1, tzinfo=UTC), datetime(2026, 4, 1, tzinfo=UTC)
        )
        assert items == []


class TestListAndRange:
    def test_list_filters(self) -> None:
        service, _, _, apps, _ = _service()
        app_id = _application(apps)
        service.create_touchpoint(
            TouchpointDraft(occurred_on=ON, kind=TouchpointKind.INTERVIEW, application_id=app_id)
        )
        service.create_touchpoint(
            TouchpointDraft(occurred_on=date(2026, 1, 11), kind=TouchpointKind.CONVERSATION)
        )

        page, total = service.list_touchpoints(TouchpointQuery(kind=TouchpointKind.INTERVIEW))
        assert total == 1
        assert page[0].application_id == app_id

        page, total = service.list_touchpoints(
            TouchpointQuery(application_id=app_id, occurred_from=date(2026, 1, 1))
        )
        assert total == 1

"""Deterministic iCalendar rendering tests."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TypedDict, Unpack

from job_tracker_api.domain.calendar import CalendarItem, render_ics

AT = datetime(2026, 1, 10, 14, 0, tzinfo=UTC)


class ItemOverrides(TypedDict, total=False):
    uid: str
    summary: str
    dtstart: datetime
    last_modified: datetime
    description: str
    dtend: datetime | None
    url: str | None
    all_day: bool


def _item(**overrides: Unpack[ItemOverrides]) -> CalendarItem:
    return CalendarItem(
        uid=overrides.get("uid", "interview-1@job-tracker"),
        summary=overrides.get("summary", "Interview: Backend Dev @ Acme"),
        dtstart=overrides.get("dtstart", AT),
        last_modified=overrides.get("last_modified", AT),
        description=overrides.get("description", ""),
        dtend=overrides.get("dtend"),
        url=overrides.get("url"),
        all_day=overrides.get("all_day", False),
    )


class TestRenderIcs:
    def test_deterministic_output(self) -> None:
        items = [_item(), _item(uid="followup-2@job-tracker", all_day=True)]
        first = render_ics(items)
        # order is caller-controlled: reversed input differs, same input is identical
        assert render_ics(items) == first
        assert first != render_ics(list(reversed(items)))

    def test_structure_and_escaping(self) -> None:
        ics = render_ics(
            [
                _item(
                    summary="Interview: Dev, Backend; AC\\ME\nLine2",
                    description="Notes, with; escapes",
                    dtend=AT.replace(hour=15),
                    url="https://example.com",
                )
            ]
        )
        assert ics.startswith("BEGIN:VCALENDAR\r\n")
        assert ics.endswith("END:VCALENDAR\r\n")
        assert "DTSTART:20260110T140000Z" in ics
        assert "DTEND:20260110T150000Z" in ics
        assert "DTSTAMP:20260110T140000Z" in ics
        assert "SUMMARY:Interview: Dev\\, Backend\\; AC\\\\ME\\nLine2" in ics
        assert "DESCRIPTION:Notes\\, with\\; escapes" in ics
        assert "\n" not in ics.replace("\r\n", "")

    def test_prodid_identifies_career_hub_api(self) -> None:
        ics = render_ics([_item()])
        assert "PRODID:-//career-hub-api//interviews//EN" in ics

    def test_all_day_event_uses_date_values(self) -> None:
        ics = render_ics([_item(all_day=True)])
        assert "DTSTART;VALUE=DATE:20260110" in ics
        assert "DTEND;VALUE=DATE:20260111" in ics

    def test_long_lines_fold(self) -> None:
        ics = render_ics([_item(summary="x" * 200)])
        folded = [line for line in ics.split("\r\n") if line.startswith(" ")]
        assert folded, "expected continuation lines"
        for line in ics.split("\r\n"):
            assert len(line.encode("utf-8")) <= 75

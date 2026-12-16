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

    def test_vcalendar_and_event_markers_exact(self) -> None:
        lines = render_ics([_item()]).split("\r\n")
        assert lines[:5] == [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//career-hub-api//interviews//EN",
            "CALSCALE:GREGORIAN",
            "METHOD:PUBLISH",
        ]
        assert "BEGIN:VEVENT" in lines
        assert lines[-3:-1] == ["END:VEVENT", "END:VCALENDAR"]

    def test_all_day_explicit_dtend_wins_over_fallback(self) -> None:
        ics = render_ics(
            [
                _item(
                    all_day=True,
                    dtstart=datetime(2026, 1, 10, tzinfo=UTC),
                    dtend=datetime(2026, 1, 13, 9, 0, tzinfo=UTC),
                )
            ]
        )
        assert "DTSTART;VALUE=DATE:20260110" in ics
        assert "DTEND;VALUE=DATE:20260113" in ics

    def test_crlf_and_lone_cr_escape_to_backslash_n(self) -> None:
        ics = render_ics([_item(summary="a\r\nb\rc")])
        assert "SUMMARY:a\\nb\\nc" in ics

    def test_naive_datetimes_are_treated_as_utc(self) -> None:
        naive = datetime(2026, 1, 10, 14, 0, tzinfo=UTC).replace(tzinfo=None)
        ics = render_ics([_item(dtstart=naive, last_modified=naive)])
        assert "DTSTART:20260110T140000Z" in ics
        assert "DTSTAMP:20260110T140000Z" in ics

    def test_line_of_exactly_75_bytes_is_not_folded(self) -> None:
        ics = render_ics([_item(summary="y" * 67)])
        assert "SUMMARY:" + "y" * 67 in ics.split("\r\n")

    def test_fold_ascii_produces_exact_continuation_lines(self) -> None:
        ics = render_ics([_item(summary="x" * 200)])
        lines = ics.split("\r\n")
        idx = lines.index("SUMMARY:" + "x" * 67)
        assert lines[idx : idx + 3] == [
            "SUMMARY:" + "x" * 67,
            " " + "x" * 74,
            " " + "x" * 59,
        ]

    def test_fold_backs_off_multibyte_char_at_boundary(self) -> None:
        ics = render_ics([_item(summary="s" * 67 + "C" * 72 + "é" + "D" * 60)])
        lines = ics.split("\r\n")
        idx = lines.index("SUMMARY:" + "s" * 67)
        assert lines[idx : idx + 3] == [
            "SUMMARY:" + "s" * 67,
            " " + "C" * 72,
            " " + "D" * 60,
        ]

    def test_fold_drops_multibyte_split_at_first_boundary(self) -> None:
        ics = render_ics([_item(summary="s" * 66 + "é" + "D" * 80)])
        lines = ics.split("\r\n")
        idx = lines.index("SUMMARY:" + "s" * 66)
        assert lines[idx : idx + 3] == [
            "SUMMARY:" + "s" * 66,
            " " + "D" * 73,
            " " + "D" * 7,
        ]

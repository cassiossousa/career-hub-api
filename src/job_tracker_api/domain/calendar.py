"""Deterministic iCalendar (RFC 5545) rendering.

``render_ics`` is pure: given ``CalendarItem`` rows it always emits the
same bytes — no wall clock, no randomness. ``DTSTAMP`` comes from the
source row's ``last_modified``, never ``datetime.now``. See
``.agents/context/0017-interviews-calendar.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

_ICS_LINE_LIMIT = 75
_PRODID = "-//job-tracker-api//interviews//EN"


@dataclass(frozen=True, slots=True)
class CalendarItem:
    """One VEVENT worth of data, already resolved to display strings."""

    uid: str
    summary: str
    dtstart: datetime
    last_modified: datetime
    description: str = ""
    dtend: datetime | None = None
    url: str | None = None
    all_day: bool = False


def _escape_text(value: str) -> str:
    """Escape TEXT values per RFC 5545 §3.3.11."""
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def _fold(line: str) -> list[str]:
    """Fold a content line to 75 octets per RFC 5545 §3.1 (UTF-8 safe)."""
    raw = line.encode("utf-8")
    if len(raw) <= _ICS_LINE_LIMIT:
        return [line]
    parts: list[str] = []
    chunk = raw[:_ICS_LINE_LIMIT]
    parts.append(chunk.decode("utf-8", errors="ignore"))
    rest = raw[_ICS_LINE_LIMIT:]
    while rest:
        take = rest[: _ICS_LINE_LIMIT - 1]
        # never split a multi-byte sequence: back off to a char boundary
        while take and (take[-1] & 0xC0) == 0x80:
            take = take[:-1]
        if not take:
            take = rest[:1]
        parts.append(" " + take.decode("utf-8", errors="ignore"))
        rest = rest[len(take) :]
    return parts


def _fmt_utc(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _fmt_date(value: date) -> str:
    return value.strftime("%Y%m%d")


def _event_lines(item: CalendarItem) -> list[str]:
    lines = [
        "BEGIN:VEVENT",
        f"UID:{_escape_text(item.uid)}",
        f"DTSTAMP:{_fmt_utc(item.last_modified)}",
    ]
    if item.all_day:
        lines.append(f"DTSTART;VALUE=DATE:{_fmt_date(item.dtstart.date())}")
        fallback = item.dtstart.date() + timedelta(days=1)
        end = item.dtend.date() if item.dtend is not None else fallback
        lines.append(f"DTEND;VALUE=DATE:{_fmt_date(end)}")
    else:
        lines.append(f"DTSTART:{_fmt_utc(item.dtstart)}")
        if item.dtend is not None:
            lines.append(f"DTEND:{_fmt_utc(item.dtend)}")
    lines.append(f"SUMMARY:{_escape_text(item.summary)}")
    if item.description:
        lines.append(f"DESCRIPTION:{_escape_text(item.description)}")
    if item.url:
        lines.append(f"URL:{_escape_text(item.url)}")
    lines.append("END:VEVENT")
    return lines


def render_ics(items: list[CalendarItem]) -> str:
    """Render a VCALENDAR document; item order is preserved as given."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:" + _PRODID,
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    for item in items:
        lines.extend(_event_lines(item))
    lines.append("END:VCALENDAR")
    folded: list[str] = []
    for line in lines:
        folded.extend(_fold(line))
    return "\r\n".join(folded) + "\r\n"

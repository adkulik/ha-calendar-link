"""Writes events as an iCalendar (RFC 5545) document. No Home Assistant code."""

import hashlib
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")


@dataclass(frozen=True, slots=True)
class Event:
    """One event. All-day events have dates, the others datetimes with a time zone."""

    start: date | datetime
    end: date | datetime
    summary: str
    description: str | None = None
    location: str | None = None

    @property
    def all_day(self) -> bool:
        """Whether the event has no time of day."""
        return not isinstance(self.start, datetime)


@dataclass(frozen=True, slots=True)
class Reminders:
    """When to remind of an event."""

    # All-day events: this many days before the event, at this time of day.
    all_day: tuple[int, time] | None = None
    # Events with a time: this many minutes before they start.
    minutes_before: int | None = None


def render(
    events: Iterable[Event],
    *,
    name: str,
    uid_seed: str,
    zone: tzinfo,
    reminders: Reminders,
    stamp: datetime,
) -> str:
    """Return the calendar document."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//adkulik//Calendar Link//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"NAME:{_text(name)}",
        f"X-WR-CALNAME:{_text(name)}",
        f"X-WR-TIMEZONE:{zone}",
        "REFRESH-INTERVAL;VALUE=DURATION:PT1H",
        "X-PUBLISHED-TTL:PT1H",
    ]
    seen: Counter[tuple[str, str]] = Counter()
    for event in sorted(events, key=_order):
        start = _moment(event.start)
        # Integrations may give a new random id at every update, so the id is worked out from the event itself. The
        # running number keeps two events with the same name and start apart.
        seen[start, event.summary] += 1
        uid = hashlib.sha256(
            "\0".join((uid_seed, start, event.summary, str(seen[start, event.summary]))).encode("utf-8", "replace")
        ).hexdigest()[:40]
        kind = ";VALUE=DATE" if event.all_day else ""
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}@calendar-link",
            f"DTSTAMP:{_moment(stamp)}",
            f"DTSTART{kind}:{start}",
            f"SUMMARY:{_text(event.summary)}",
            # An all-day event such as a waste collection must not mark the whole day as busy.
            f"TRANSP:{'TRANSPARENT' if event.all_day else 'OPAQUE'}",
        ]
        # The end has to be later than the start. Without one, the event is a moment.
        if (end := _moment(event.end)) > start:
            lines.append(f"DTEND{kind}:{end}")
        if event.description:
            lines.append(f"DESCRIPTION:{_text(event.description)}")
        if event.location:
            lines.append(f"LOCATION:{_text(event.location)}")
        if (trigger := _trigger(event, reminders, zone)) is not None:
            lines += [
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                f"DESCRIPTION:{_text(event.summary)}",
                f"TRIGGER:{_duration(trigger)}",
                "END:VALARM",
            ]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "".join(f"{_fold(line)}\r\n" for line in lines)


def _order(event: Event) -> tuple[str, str, str, str, str]:
    return (
        _moment(event.start),
        event.summary,
        _moment(event.end),
        event.description or "",
        event.location or "",
    )


def _moment(value: date | datetime) -> str:
    """Write a date, or a time in UTC (which needs no time zone definition)."""
    if isinstance(value, datetime):
        return f"{value.astimezone(UTC):%Y%m%dT%H%M%SZ}"
    return f"{value:%Y%m%d}"


def _trigger(event: Event, reminders: Reminders, zone: tzinfo) -> timedelta | None:
    """Return when to remind, counted from the start of the event."""
    if not event.all_day:
        if reminders.minutes_before is None:
            return None
        return timedelta(minutes=-reminders.minutes_before)
    if reminders.all_day is None:
        return None
    days, at = reminders.all_day
    # In UTC, so that a change to or from summer time in between is counted.
    start = datetime.combine(event.start, time(), zone).astimezone(UTC)
    remind = datetime.combine(event.start - timedelta(days=days), at, zone).astimezone(UTC)
    return remind - start


def _duration(delta: timedelta) -> str:
    minutes = round(delta.total_seconds() / 60)
    hours, rest = divmod(abs(minutes), 60)
    text = (f"{hours}H" if hours else "") + (f"{rest}M" if rest or not hours else "")
    return f"{'-' if minutes < 0 else ''}PT{text}"


def _text(value: str) -> str:
    value = _CONTROL.sub("", value.replace("\r\n", "\n").replace("\r", "\n"))
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """Break a line at 75 bytes, never inside a character."""
    parts: list[str] = []
    part, size, limit = "", 0, 75
    for char in line:
        width = len(char.encode("utf-8", "replace"))
        if size + width > limit:
            parts.append(part)
            part, size, limit = "", 0, 74  # the space that starts a continuation counts too
        part += char
        size += width
    return "\r\n ".join([*parts, part])

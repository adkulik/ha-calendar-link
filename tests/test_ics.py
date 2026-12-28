"""The document, checked with an independent parser."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from icalendar import Calendar

from custom_components.calendar_link.ics import Event, Reminders, render

ZONE = ZoneInfo("Europe/Budapest")
STAMP = datetime(2026, 12, 28, 12, tzinfo=UTC)


def write(*events, reminders=None, name="Kuka", seed="a"):
    """Render the events."""
    return render(events, name=name, uid_seed=seed, zone=ZONE, reminders=reminders or Reminders(), stamp=STAMP)


def read(text):
    """Parse the events of a document."""
    return Calendar.from_ical(text).walk("VEVENT")


def waste(day=date(2027, 1, 7), summary="Vegyes hulladék"):
    """Return an all-day event."""
    return Event(day, day + timedelta(days=1), summary)


def test_all_day_event():
    """A waste collection is a whole day that does not mark the day as busy."""
    text = write(waste())
    calendar = Calendar.from_ical(text)
    assert calendar["X-WR-CALNAME"] == "Kuka"
    (event,) = read(text)
    assert event.decoded("DTSTART") == date(2027, 1, 7)
    assert event.decoded("DTEND") == date(2027, 1, 8)
    assert event["SUMMARY"] == "Vegyes hulladék"
    assert event["TRANSP"] == "TRANSPARENT"
    assert not event.walk("VALARM")


@pytest.mark.parametrize("month", [1, 7])
def test_timed_event_in_winter_and_summer(month):
    """The moment stays the same, without a time zone definition."""
    start = datetime(2027, month, 1, 9, tzinfo=ZONE)
    text = write(Event(start, start + timedelta(hours=1), "Fogorvos"))
    assert "TZID" not in text
    (event,) = read(text)
    assert event.decoded("DTSTART") == start
    assert event.decoded("DTEND") == start + timedelta(hours=1)
    assert event["TRANSP"] == "OPAQUE"


def test_special_characters_and_long_lines():
    """Nothing gets lost or can add lines of its own."""
    summary = "Árvíztűrő; tükörfúrógép, 100\\2 🗑️ " * 8
    evil = "x\r\nEND:VEVENT\nBEGIN:VEVENT\rSUMMARY:y\x00"
    text = write(
        Event(date(2027, 1, 7), date(2027, 1, 8), summary, description=evil, location="Szirák, Fő út 1."),
        name="Kuka\nX-EVIL:1",
    )
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    assert "\n" not in text.replace("\r\n", "")
    (event,) = read(text)
    assert event["SUMMARY"] == summary
    assert event["DESCRIPTION"] == "x\nEND:VEVENT\nBEGIN:VEVENT\nSUMMARY:y"
    assert event["LOCATION"] == "Szirák, Fő út 1."
    assert "X-EVIL" not in Calendar.from_ical(text)


def test_ids_are_stable_and_unique():
    """The order in which a calendar gives its events does not matter."""
    first = Event(date(2027, 1, 7), date(2027, 1, 8), "Kuka", description="A")
    second = Event(date(2027, 1, 7), date(2027, 1, 8), "Kuka", description="B")
    one, two = write(first, second, waste()), write(waste(), second, first)
    assert one == two
    assert len({event["UID"] for event in read(one)}) == 3
    assert {event["UID"] for event in read(write(waste(), seed="b"))}.isdisjoint(e["UID"] for e in read(one))


@pytest.mark.parametrize(
    ("day", "setting", "expected"),
    [
        (date(2027, 1, 7), (1, time(19)), datetime(2027, 1, 6, 19, tzinfo=ZONE)),
        (date(2027, 1, 7), (0, time(6, 30)), datetime(2027, 1, 7, 6, 30, tzinfo=ZONE)),
        (date(2027, 1, 7), (0, time(0)), datetime(2027, 1, 7, 0, tzinfo=ZONE)),
        # Summer time starts on this night.
        (date(2027, 3, 28), (0, time(6)), datetime(2027, 3, 28, 6, tzinfo=ZONE)),
        (date(2027, 3, 29), (1, time(1)), datetime(2027, 3, 28, 1, tzinfo=ZONE)),
    ],
)
def test_all_day_reminder(day, setting, expected):
    """The reminder comes at the time of day that was asked for."""
    (alarm,) = read(write(waste(day), reminders=Reminders(all_day=setting)))[0].walk("VALARM")
    start = datetime.combine(day, time(), ZONE).astimezone(UTC)
    assert start + alarm.decoded("TRIGGER") == expected.astimezone(UTC)


def test_reminder_text():
    """Some apps are strict about the form of the duration."""
    assert "TRIGGER:-PT5H\r\n" in write(waste(), reminders=Reminders(all_day=(1, time(19))))
    start = datetime(2027, 1, 7, 9, tzinfo=ZONE)
    meeting = Event(start, start, "x")
    assert "TRIGGER:-PT1H30M\r\n" in write(meeting, reminders=Reminders(minutes_before=90))
    assert "TRIGGER:PT0M\r\n" in write(meeting, reminders=Reminders(minutes_before=0))
    assert "VALARM" not in write(meeting, reminders=Reminders(all_day=(1, time(19))))
    assert "VALARM" not in write(waste(), reminders=Reminders(minutes_before=5))


def test_moment_and_broken_text():
    """An end that equals the start is not allowed in the document, and half characters cannot be written."""
    start = datetime(2027, 1, 7, 9, tzinfo=ZONE)
    text = write(Event(start, start, "a\ud800b"))
    assert "DTEND" not in text
    assert read(text)[0]["SUMMARY"] == "ab"


def test_empty_calendar():
    """No events is still a valid document."""
    assert read(write()) == []

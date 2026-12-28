"""A small calendar to test with."""

from datetime import date, datetime

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.calendar_link.const import DOMAIN

TOKEN = "t" * 43
URL = f"/api/calendar_link/{TOKEN}.ics"


class FakeCalendar(CalendarEntity):
    """A calendar with fixed events."""

    def __init__(self, name, events):
        """Set up the calendar."""
        self._attr_name = name
        self._attr_unique_id = name
        self.events = events
        self.error = None

    @property
    def event(self):
        """Return no current event."""
        return None

    async def async_get_events(self, hass, start_date, end_date):
        """Return the events in the range."""
        if self.error:
            raise self.error
        return [e for e in self.events if e.start_datetime_local < end_date and e.end_datetime_local > start_date]


def day(year, month, number, summary, **more):
    """Return an all-day event."""
    start = date(year, month, number)
    return CalendarEvent(start=start, end=date.fromordinal(start.toordinal() + 1), summary=summary, **more)


def timed(start: datetime, end: datetime, summary, **more):
    """Return an event with a time."""
    return CalendarEvent(start=start, end=end, summary=summary, **more)


async def add_calendars(hass, *calendars):
    """Add the calendars to Home Assistant."""
    await hass.config.async_set_time_zone("Europe/Budapest")
    assert await async_setup_component(hass, "calendar", {})
    await hass.data["calendar"].async_add_entities(list(calendars))


async def add_link(hass, calendars=("calendar.kuka",), title="Kuka", token=TOKEN, **options):
    """Add a link."""
    entry = MockConfigEntry(
        domain=DOMAIN, title=title, data={"token": token}, options={"calendars": list(calendars), **options}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry

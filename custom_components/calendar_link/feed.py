"""Collects the events of a link from its calendars."""

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, time, timedelta

from homeassistant.components.calendar import DATA_COMPONENT
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CALENDARS,
    CONF_DAYS_AHEAD,
    CONF_DAYS_BACK,
    CONF_DETAILS,
    CONF_EXCLUDE,
    CONF_INCLUDE,
    CONF_REMINDER,
    CONF_REMINDER_MINUTES,
    CONF_REMINDER_TIME,
    DEFAULT_DAYS_AHEAD,
    DEFAULT_DAYS_BACK,
    DEFAULT_REMINDER_TIME,
    DOMAIN,
    REMINDER_DAY_BEFORE,
    REMINDER_NONE,
)
from .ics import Event, Reminders, render
from .visitors import DATA_VISITORS

_LOGGER = logging.getLogger(__name__)

TIMEOUT = 30
REPORT_AFTER = timedelta(hours=1)

type CalendarLinkConfigEntry = ConfigEntry[Feed]


class FeedUnavailable(Exception):
    """The events cannot be read now. Apps should keep the ones they have."""


class Feed:
    """The events behind one link."""

    def __init__(self, hass: HomeAssistant, entry: CalendarLinkConfigEntry) -> None:
        """Set up the feed."""
        self.hass = hass
        self.entry = entry
        self.last_fetched: datetime | None = None
        self.last_app: str | None = None
        # Until when opening the settings goes straight to the address (time of the event loop).
        self.show_link_until = 0.0
        self._failing_since: datetime | None = None
        self._listeners: list[Callable[[], None]] = []

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call the listener after each fetch."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def async_fetched(self, app: str) -> None:
        """Note that an app has fetched the link."""
        self.last_fetched = dt_util.utcnow()
        self.last_app = app
        self.hass.data[DATA_VISITORS].async_seen(self.entry, app)
        for listener in list(self._listeners):
            listener()

    async def async_render(self, stamp: datetime) -> str:
        """Return the calendar document, or raise FeedUnavailable."""
        # Calendars fill up while Home Assistant starts. An empty answer now would empty the phones.
        if self.hass.state is not CoreState.running:
            raise FeedUnavailable
        options = self.entry.options
        now = dt_util.now()
        start = dt_util.start_of_local_day(now) - timedelta(days=options.get(CONF_DAYS_BACK, DEFAULT_DAYS_BACK))
        end = dt_util.start_of_local_day(now) + timedelta(days=options.get(CONF_DAYS_AHEAD, DEFAULT_DAYS_AHEAD) + 1)
        calendars: list[str] = options[CONF_CALENDARS]
        results = await asyncio.gather(*(self._async_events(entity_id, start, end) for entity_id in calendars))
        failed = [entity_id for entity_id, events in zip(calendars, results, strict=True) if events is None]
        self._report(failed)
        if failed:
            raise FeedUnavailable
        events = [event for events in results for event in events or [] if self._wanted(event)]
        return await self.hass.async_add_executor_job(
            lambda: render(
                events,
                name=self.entry.title,
                uid_seed=self.entry.entry_id,
                zone=dt_util.get_default_time_zone(),
                reminders=self._reminders(),
                stamp=stamp,
            )
        )

    async def _async_events(self, entity_id: str, start: datetime, end: datetime) -> list[Event] | None:
        """Return the events of a calendar, or None if it cannot be read."""
        component = self.hass.data.get(DATA_COMPONENT)
        entity = component.get_entity(entity_id) if component else None
        if entity is None or not entity.available:
            return None
        try:
            async with asyncio.timeout(TIMEOUT):
                found = await entity.async_get_events(self.hass, start, end)
        except Exception as err:  # noqa: BLE001  (any integration may be behind the calendar)
            _LOGGER.debug("Could not read %s: %s", entity_id, type(err).__name__)
            return None
        details = self.entry.options.get(CONF_DETAILS, False)
        return [
            Event(
                start=event.start,
                end=event.end,
                summary=event.summary or "",
                description=event.description if details else None,
                location=event.location if details else None,
            )
            for event in found
        ]

    def _wanted(self, event: Event) -> bool:
        name = event.summary.casefold()
        include, exclude = (
            [text for word in self.entry.options.get(key, []) if (text := word.strip().casefold())]
            for key in (CONF_INCLUDE, CONF_EXCLUDE)
        )
        return (not include or any(word in name for word in include)) and not any(word in name for word in exclude)

    def _reminders(self) -> Reminders:
        options = self.entry.options
        all_day = None
        if (kind := options.get(CONF_REMINDER, REMINDER_NONE)) != REMINDER_NONE:
            at = time.fromisoformat(options.get(CONF_REMINDER_TIME, DEFAULT_REMINDER_TIME))
            all_day = (1 if kind == REMINDER_DAY_BEFORE else 0, at)
        minutes = options.get(CONF_REMINDER_MINUTES)
        return Reminders(all_day=all_day, minutes_before=None if minutes is None else int(minutes))

    @callback
    def _report(self, failed: list[str]) -> None:
        """Tell the user about calendars that stay unreadable, and take it back once they work."""
        # The link may have been removed, or set up again, while the calendars were being read.
        if self.entry.state is not ConfigEntryState.LOADED or self.entry.runtime_data is not self:
            return
        if not failed:
            self._failing_since = None
            self.async_clear_issue()
            return
        now = dt_util.utcnow()
        self._failing_since = self._failing_since or now
        registry = er.async_get(self.hass)
        deleted = any(
            registry.async_get(entity_id) is None and self.hass.states.get(entity_id) is None for entity_id in failed
        )
        if deleted or now - self._failing_since >= REPORT_AFTER:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                self._issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="calendar_unavailable",
                translation_placeholders={"link": self.entry.title, "calendars": ", ".join(failed)},
            )

    @property
    def _issue_id(self) -> str:
        return f"calendar_unavailable_{self.entry.entry_id}"

    @callback
    def async_clear_issue(self) -> None:
        """Remove the repair issue of this link."""
        ir.async_delete_issue(self.hass, DOMAIN, self._issue_id)

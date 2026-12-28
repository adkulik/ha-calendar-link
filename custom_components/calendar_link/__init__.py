"""Calendar Link: subscribe to Home Assistant calendars from any calendar app."""

from homeassistant.const import Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.entity_registry import EventEntityRegistryUpdatedData
from homeassistant.helpers.event import async_track_entity_registry_updated_event
from homeassistant.helpers.typing import ConfigType

from .const import CONF_CALENDARS, DOMAIN
from .feed import CalendarLinkConfigEntry, Feed
from .http import CalendarLinkView, SubscribeView

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the addresses all links are under."""
    hass.http.register_view(CalendarLinkView(hass))
    hass.http.register_view(SubscribeView(hass))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CalendarLinkConfigEntry) -> bool:
    """Set up a link."""
    entry.runtime_data = Feed(hass, entry)

    @callback
    def follow_rename(event: Event[EventEntityRegistryUpdatedData]) -> None:
        """Keep a calendar in the link when its entity ID changes."""
        if event.data["action"] != "update" or "old_entity_id" not in event.data:
            return
        old, new = event.data["old_entity_id"], event.data["entity_id"]
        calendars = [new if entity_id == old else entity_id for entity_id in entry.options[CONF_CALENDARS]]
        hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_CALENDARS: calendars})

    entry.async_on_unload(async_track_entity_registry_updated_event(hass, entry.options[CONF_CALENDARS], follow_rename))
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_reload(hass: HomeAssistant, entry: CalendarLinkConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: CalendarLinkConfigEntry) -> bool:
    """Unload a link. Its address stops working."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        entry.runtime_data.async_clear_issue()
    return unloaded

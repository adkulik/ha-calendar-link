"""Calendar Link: subscribe to Home Assistant calendars from any calendar app."""

from homeassistant.const import Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.entity_registry import EventEntityRegistryUpdatedData
from homeassistant.helpers.event import async_track_entity_registry_updated_event
from homeassistant.helpers.typing import ConfigType

from .const import CONF_CALENDARS, CONF_NOTIFY_TARGETS, DOMAIN
from .feed import CalendarLinkConfigEntry, Feed
from .http import CalendarLinkView, SubscribeView
from .visitors import DATA_VISITORS, Visitors

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the addresses all links are under."""
    visitors = hass.data[DATA_VISITORS] = Visitors(hass)
    await visitors.async_load()
    hass.http.register_view(CalendarLinkView(hass))
    hass.http.register_view(SubscribeView(hass))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CalendarLinkConfigEntry) -> bool:
    """Set up a link."""
    entry.runtime_data = Feed(hass, entry)

    @callback
    def follow_rename(event: Event[EventEntityRegistryUpdatedData]) -> None:
        """Keep calendars and notification targets when their entity IDs change."""
        if event.data["action"] != "update" or "old_entity_id" not in event.data:
            return
        old, new = event.data["old_entity_id"], event.data["entity_id"]
        renamed = {
            key: [new if entity_id == old else entity_id for entity_id in entry.options.get(key, [])]
            for key in (CONF_CALENDARS, CONF_NOTIFY_TARGETS)
        }
        hass.config_entries.async_update_entry(entry, options={**entry.options, **renamed})

    entities = [*entry.options[CONF_CALENDARS], *entry.options.get(CONF_NOTIFY_TARGETS, [])]
    entry.async_on_unload(async_track_entity_registry_updated_event(hass, entities, follow_rename))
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


async def async_remove_entry(hass: HomeAssistant, entry: CalendarLinkConfigEntry) -> None:
    """Forget who used the link."""
    if visitors := hass.data.get(DATA_VISITORS):
        visitors.async_forget(entry.entry_id)

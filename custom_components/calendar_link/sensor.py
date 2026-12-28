"""Shows when an app last fetched a link."""

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import RestoreSensor, SensorDeviceClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .feed import CalendarLinkConfigEntry

PARALLEL_UPDATES = 0
ATTR_APP = "app"


async def async_setup_entry(
    hass: HomeAssistant, entry: CalendarLinkConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Set up the sensor of a link."""
    async_add_entities([LastFetchedSensor(entry)])


class LastFetchedSensor(RestoreSensor):
    """The time of the last fetch."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "last_fetched"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: CalendarLinkConfigEntry) -> None:
        """Set up the sensor."""
        self._feed = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_last_fetched"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Calendar Link",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Take over the last known time, and follow new fetches."""
        await super().async_added_to_hass()
        if (data := await self.async_get_last_sensor_data()) and isinstance(data.native_value, datetime):
            self._feed.last_fetched = data.native_value
        if state := await self.async_get_last_state():
            self._feed.last_app = state.attributes.get(ATTR_APP)
        self.async_on_remove(self._feed.async_add_listener(self.async_write_ha_state))

    @property
    def native_value(self) -> datetime | None:
        """Return the time of the last fetch."""
        return self._feed.last_fetched

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return which app it was."""
        return {ATTR_APP: self._feed.last_app}

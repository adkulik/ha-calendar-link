"""Remembers which apps have fetched a link, and tells about new ones."""

import logging
from typing import TYPE_CHECKING

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util.hass_dict import HassKey

from .const import CONF_NOTIFY_NEW_APP, CONF_NOTIFY_TARGETS, DOMAIN

if TYPE_CHECKING:
    from .feed import CalendarLinkConfigEntry

_LOGGER = logging.getLogger(__name__)

DATA_VISITORS: HassKey[Visitors] = HassKey(f"{DOMAIN}_visitors")
SAVE_DELAY = 5
# The app names itself, so whoever has the address could invent any number of them.
MAX_APPS = 20


class Visitors:
    """The apps of all links."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Set up the memory."""
        self.hass = hass
        self._store: Store[dict[str, list[str]]] = Store(hass, 1, DOMAIN)
        self._apps: dict[str, list[str]] = {}

    async def async_load(self) -> None:
        """Read what was saved."""
        self._apps = await self._store.async_load() or {}

    @callback
    def async_seen(self, entry: CalendarLinkConfigEntry, app: str) -> None:
        """Note a fetch, and tell about it if the app is new for the link."""
        apps = self._apps.setdefault(entry.entry_id, [])
        if app in apps or len(apps) >= MAX_APPS:
            return
        apps.append(app)
        self._store.async_delay_save(lambda: self._apps, SAVE_DELAY)
        if entry.options.get(CONF_NOTIFY_NEW_APP, True):
            entry.async_create_background_task(self.hass, self._async_tell(entry, app), "calendar_link_new_app")

    @callback
    def async_forget(self, entry_id: str) -> None:
        """Start over: the link is gone, or has a new address."""
        if self._apps.pop(entry_id, None) is not None:
            self._store.async_delay_save(lambda: self._apps, SAVE_DELAY)

    async def _async_tell(self, entry: CalendarLinkConfigEntry, app: str) -> None:
        texts = await async_get_translations(self.hass, self.hass.config.language, "exceptions", [DOMAIN])
        prefix = f"component.{DOMAIN}.exceptions."
        title = texts[f"{prefix}new_app_title.message"].format(link=entry.title)
        message = texts[f"{prefix}new_app.message"].format(link=entry.title, app=app)
        persistent_notification.async_create(self.hass, message, title, f"{DOMAIN}_{entry.entry_id}_{app}")
        for target in entry.options.get(CONF_NOTIFY_TARGETS, []):
            try:
                await self.hass.services.async_call(
                    "notify", "send_message", {"entity_id": target, "title": title, "message": message}, blocking=True
                )
            except Exception as err:  # noqa: BLE001  (any integration may be behind the entity)
                _LOGGER.warning("Could not send the notification to %s: %s", target, type(err).__name__)

"""Diagnostics of a link, without its secret address."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_PASSWORD_HASH, CONF_TOKEN
from .feed import CalendarLinkConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: CalendarLinkConfigEntry) -> dict[str, Any]:
    """Return what helps to find a problem."""
    feed = entry.runtime_data
    return {
        "data": async_redact_data(entry.data, {CONF_TOKEN, CONF_PASSWORD_HASH}),
        "options": dict(entry.options),
        "last_fetched": feed.last_fetched.isoformat() if feed.last_fetched else None,
        "last_app": feed.last_app,
    }

"""Serves the links."""

import hashlib
import hmac
from datetime import UTC, datetime

from aiohttp import hdrs, web
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.http import HomeAssistantView
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.util import dt as dt_util

from .const import CONF_TOKEN, DOMAIN
from .feed import CalendarLinkConfigEntry, FeedUnavailable

PATH = "/api/calendar_link/{token}.ics"
SUBSCRIBE_PATH = "/api/calendar_link/{token}/subscribe"

_FIXED_STAMP = datetime(2000, 1, 1, tzinfo=UTC)
_RETRY_AFTER = "900"

# Parts of the User-Agent header, in the order they are looked for.
_APPS = (
    ("google", "Google"),
    ("microsoft", "Outlook"),
    ("outlook", "Outlook"),
    ("dataaccessd", "Apple"),
    ("calendaragent", "Apple"),
    ("ios/", "Apple"),
    ("macos/", "Apple"),
    ("thunderbird", "Thunderbird"),
    ("icsx5", "ICSx5"),
    ("davx5", "DAVx5"),
)


class CalendarLinkView(HomeAssistantView):
    """Gives the events of a link to anyone who has its address."""

    url = PATH
    name = "api:calendar_link"
    # Calendar apps cannot sign in: the secret part of the address is the key.
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        """Set up the view."""
        self.hass = hass

    async def get(self, request: web.Request, token: str) -> web.Response:
        """Return the calendar."""
        return await self._async_answer(request, token)

    async def head(self, request: web.Request, token: str) -> web.Response:
        """Return the headers only."""
        return await self._async_answer(request, token)

    async def _async_answer(self, request: web.Request, token: str) -> web.Response:
        if (entry := async_find(self.hass, token)) is None:
            return web.Response(status=404)
        if entry.state is not ConfigEntryState.LOADED:
            return _unavailable()
        feed = entry.runtime_data
        try:
            # Same events, same text: the time of writing is put in afterwards, so that the tag changes only with them.
            body = await feed.async_render(_FIXED_STAMP)
        except FeedUnavailable:
            return _unavailable()
        etag = hashlib.sha256(body.encode()).hexdigest()[:32]
        headers = {hdrs.CACHE_CONTROL: "private, no-cache", hdrs.ETAG: f'"{etag}"'}
        if request.method == hdrs.METH_GET:
            feed.async_fetched(_app(request.headers.get(hdrs.USER_AGENT, "")))
        if any(tag.value in (etag, "*") for tag in request.if_none_match or ()):
            return web.Response(status=304, headers=headers)
        body = body.replace(f"DTSTAMP:{_FIXED_STAMP:%Y%m%dT%H%M%SZ}", f"DTSTAMP:{dt_util.utcnow():%Y%m%dT%H%M%SZ}")
        return web.Response(
            body=body.encode(),
            headers={
                **headers,
                hdrs.CONTENT_TYPE: "text/calendar; charset=utf-8",
                hdrs.CONTENT_DISPOSITION: 'inline; filename="calendar.ics"',
            },
        )


class SubscribeView(HomeAssistantView):
    """Opens the calendar app of the device. A page of Home Assistant cannot link to webcal addresses itself."""

    url = SUBSCRIBE_PATH
    name = "api:calendar_link:subscribe"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        """Set up the view."""
        self.hass = hass

    async def get(self, request: web.Request, token: str) -> web.Response:
        """Send the browser to the calendar app."""
        if async_find(self.hass, token) is None or (address := async_address(self.hass, token)) is None:
            return web.Response(status=404)
        return web.Response(status=302, headers={hdrs.LOCATION: webcal(address), hdrs.CACHE_CONTROL: "no-store"})


@callback
def async_find(hass: HomeAssistant, token: str) -> CalendarLinkConfigEntry | None:
    """Return the link with this secret."""
    found = None
    for entry in hass.config_entries.async_entries(DOMAIN, include_ignore=False, include_disabled=False):
        if hmac.compare_digest(entry.data[CONF_TOKEN].encode(), token.encode("utf-8", "replace")):
            found = entry
    return found


@callback
def async_address(hass: HomeAssistant, token: str, path: str = PATH) -> str | None:
    """Return the full address, or None if Home Assistant does not know how it is reached from outside."""
    try:
        base = get_url(hass, allow_internal=False, allow_ip=True)
    except NoURLAvailableError:
        return None
    return base + path.format(token=token)


def webcal(address: str) -> str:
    """Return the address in the form that offers a subscription instead of a one-time import."""
    return "webcal" + address[address.index("://") :]


def _unavailable() -> web.Response:
    """Not an empty calendar and not a missing one: apps keep what they have and try again later."""
    return web.Response(status=503, headers={hdrs.RETRY_AFTER: _RETRY_AFTER})


def _app(user_agent: str) -> str:
    """Name the app that asked."""
    user_agent = user_agent.lower()
    return next((app for part, app in _APPS if part in user_agent), "Other")

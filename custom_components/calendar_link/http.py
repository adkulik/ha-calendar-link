"""Serves the links."""

import hashlib
import hmac
import re
from collections import defaultdict
from datetime import UTC, datetime
from html import escape

from aiohttp import hdrs, web
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.http import HomeAssistantView
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.util import dt as dt_util

from .const import CONF_PASSWORD_HASH, CONF_TOKEN, DOMAIN
from .feed import CalendarLinkConfigEntry, FeedUnavailable
from .password import Throttle, check_password, read_basic

PATH = "/api/calendar_link/{token}.ics"
SUBSCRIBE_PATH = "/api/calendar_link/{token}/subscribe"

_FIXED_STAMP = datetime(2000, 1, 1, tzinfo=UTC)
_NOT_A_NAME = re.compile(r"[^A-Za-z0-9 ._-]")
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
    ("mozilla", "Web browser"),
)


_PAGE_TEXTS = {
    "en": (
        "en",
        "Open in Calendar",
        "The button starts without encryption. For private calendars, or if nothing happens, add this address by hand as a subscribed calendar in your calendar app:",
    ),
    "hu": (
        "hu",
        "Megnyitás a Naptárban",
        "A gomb titkosítás nélkül indul. Személyes naptárnál, vagy ha nem történik semmi, ezt a címet add hozzá kézzel feliratkozásként a naptárappodban:",
    ),
}
_PAGE = """<!DOCTYPE html>
<html lang="{language}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ font: 17px/1.5 system-ui, sans-serif; max-width: 26rem; margin: 18vh auto 0; padding: 0 1.5rem; text-align: center; }}
h1 {{ font-size: 1.5rem; overflow-wrap: anywhere; }}
a {{ display: block; margin: 2rem 0; padding: .9rem; border-radius: 999px; background: #0b7fab; color: #fff;
  font-weight: 600; text-decoration: none; }}
code {{ font-size: .8rem; overflow-wrap: anywhere; -webkit-user-select: all; user-select: all; }}
</style>
</head>
<body>
<h1>{title}</h1>
<a href="{link}">{button}</a>
<p>{hint}</p>
<code>{address}</code>
</body>
</html>
"""


class CalendarLinkView(HomeAssistantView):
    """Gives the events of a link to anyone who has its address."""

    url = PATH
    name = "api:calendar_link"
    # Calendar apps cannot sign in: the secret part of the address is the key.
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        """Set up the view."""
        self.hass = hass
        self._throttles: dict[str, Throttle] = defaultdict(Throttle)

    async def get(self, request: web.Request, token: str) -> web.Response:
        """Return the calendar."""
        return await self._async_answer(request, token)

    async def head(self, request: web.Request, token: str) -> web.Response:
        """Return the headers only."""
        return await self._async_answer(request, token)

    async def _async_answer(self, request: web.Request, token: str) -> web.Response:
        if (entry := async_find(self.hass, token)) is None:
            return web.Response(status=404)
        if (refusal := await self._async_refuse(request, entry)) is not None:
            return refusal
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

    async def _async_refuse(self, request: web.Request, entry: CalendarLinkConfigEntry) -> web.Response | None:
        """Ask for the password of the link, if it has one."""
        if (kept := entry.data.get(CONF_PASSWORD_HASH)) is None:
            return None
        password = read_basic(request.headers.get(hdrs.AUTHORIZATION))
        if password is not None:
            throttle = self._throttles[entry.entry_id]
            async with throttle.lock:
                now = self.hass.loop.time()
                if throttle.blocked(now):
                    return web.Response(status=429, headers={hdrs.RETRY_AFTER: _RETRY_AFTER})
                if await self.hass.async_add_executor_job(check_password, password, kept):
                    return None
                throttle.add_wrong(now)
        return web.Response(status=401, headers={hdrs.WWW_AUTHENTICATE: 'Basic realm="Calendar Link", charset="UTF-8"'})


class SubscribeView(HomeAssistantView):
    """A page with a button that opens the calendar app. Home Assistant removes webcal links from its own texts."""

    url = SUBSCRIBE_PATH
    name = "api:calendar_link:subscribe"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        """Set up the view."""
        self.hass = hass

    async def get(self, request: web.Request, token: str) -> web.Response:
        """Return the page."""
        if (entry := async_find(self.hass, token)) is None or (address := async_address(self.hass, token)) is None:
            return web.Response(status=404)
        hungarian = request.headers.get(hdrs.ACCEPT_LANGUAGE, "").lower().startswith("hu")
        language, button, hint = _PAGE_TEXTS["hu" if hungarian else "en"]
        page = _PAGE.format(
            language=language,
            title=escape(entry.title),
            link=escape(webcal(address)),
            button=button,
            hint=hint,
            address=escape(address),
        )
        return web.Response(
            text=page,
            content_type="text/html",
            headers={
                hdrs.CACHE_CONTROL: "no-store",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
                "X-Robots-Tag": "noindex",
            },
        )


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
    lower = user_agent.lower()
    if found := next((app for part, app in _APPS if part in lower), None):
        return found
    # Whatever the app calls itself, without anything that could be more than a name.
    name = _NOT_A_NAME.sub("", user_agent.partition("/")[0]).strip()[:30]
    return f"Other ({name})" if name else "Other"

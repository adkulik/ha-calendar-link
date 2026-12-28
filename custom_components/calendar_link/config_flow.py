"""Setup and settings of a link."""

import secrets
from typing import Any, override
from urllib.parse import quote

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    FlowType,
    OptionsFlow,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector

from .const import (
    CONF_CALENDARS,
    CONF_DAYS_AHEAD,
    CONF_DAYS_BACK,
    CONF_DETAILS,
    CONF_EXCLUDE,
    CONF_INCLUDE,
    CONF_NOTIFY_NEW_APP,
    CONF_NOTIFY_TARGETS,
    CONF_PASSWORD_HASH,
    CONF_REMINDER,
    CONF_REMINDER_MINUTES,
    CONF_REMINDER_TIME,
    CONF_TOKEN,
    DEFAULT_DAYS_AHEAD,
    DEFAULT_DAYS_BACK,
    DEFAULT_REMINDER_TIME,
    DOMAIN,
    REMINDER_DAY_BEFORE,
    REMINDER_NONE,
    REMINDER_SAME_DAY,
)
from .feed import CalendarLinkConfigEntry
from .http import SUBSCRIBE_PATH, async_address, webcal
from .password import MIN_LENGTH, hash_password
from .visitors import DATA_VISITORS

CONF_PASSWORD = "password"
CONF_REMOVE = "remove"
SECTION_MORE = "more"
SHOW_LINK = "show_link"
SHOW_LINK_SECONDS = 30

DEFAULTS: dict[str, Any] = {
    CONF_REMINDER: REMINDER_DAY_BEFORE,
    CONF_REMINDER_TIME: DEFAULT_REMINDER_TIME,
}


def _days(maximum: int) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(min=0, max=maximum, step=1, mode=selector.NumberSelectorMode.BOX)
    )


PASSWORD = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD, autocomplete="new-password")
)


def _schema(values: dict[str, Any], *, new: bool = False) -> vol.Schema:
    """Return the form, filled in with the values."""
    # Suggested values, not defaults: the frontend leaves emptied fields out, and a default would bring them back.
    words = selector.TextSelector(selector.TextSelectorConfig(multiple=True))
    minutes = values.get(CONF_REMINDER_MINUTES)
    return vol.Schema(
        {
            vol.Required(CONF_NAME, default=values.get(CONF_NAME, vol.UNDEFINED)): selector.TextSelector(),
            vol.Required(CONF_CALENDARS, default=values.get(CONF_CALENDARS, vol.UNDEFINED)): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="calendar", multiple=True)
            ),
            vol.Required(CONF_REMINDER, default=values.get(CONF_REMINDER, REMINDER_NONE)): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[REMINDER_DAY_BEFORE, REMINDER_SAME_DAY, REMINDER_NONE],
                    translation_key=CONF_REMINDER,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Required(
                CONF_REMINDER_TIME, default=values.get(CONF_REMINDER_TIME, DEFAULT_REMINDER_TIME)
            ): selector.TimeSelector(),
            vol.Required(SECTION_MORE): section(
                vol.Schema(
                    {
                        **({vol.Optional(CONF_PASSWORD): PASSWORD} if new else {}),
                        vol.Optional(
                            CONF_REMINDER_MINUTES,
                            description=None if minutes is None else {"suggested_value": minutes},
                        ): selector.NumberSelector(
                            selector.NumberSelectorConfig(
                                min=0,
                                max=10080,
                                step=1,
                                mode=selector.NumberSelectorMode.BOX,
                                unit_of_measurement="min",
                            )
                        ),
                        vol.Required(CONF_DETAILS, default=values.get(CONF_DETAILS, False)): selector.BooleanSelector(),
                        vol.Optional(
                            CONF_INCLUDE, description={"suggested_value": values.get(CONF_INCLUDE, [])}
                        ): words,
                        vol.Optional(
                            CONF_EXCLUDE, description={"suggested_value": values.get(CONF_EXCLUDE, [])}
                        ): words,
                        vol.Required(
                            CONF_NOTIFY_NEW_APP, default=values.get(CONF_NOTIFY_NEW_APP, True)
                        ): selector.BooleanSelector(),
                        vol.Optional(
                            CONF_NOTIFY_TARGETS, description={"suggested_value": values.get(CONF_NOTIFY_TARGETS, [])}
                        ): selector.EntitySelector(selector.EntitySelectorConfig(domain="notify", multiple=True)),
                        vol.Required(CONF_DAYS_BACK, default=values.get(CONF_DAYS_BACK, DEFAULT_DAYS_BACK)): _days(365),
                        vol.Required(CONF_DAYS_AHEAD, default=values.get(CONF_DAYS_AHEAD, DEFAULT_DAYS_AHEAD)): _days(
                            730
                        ),
                    }
                ),
                {"collapsed": True},
            ),
        }
    )


def _read(user_input: dict[str, Any]) -> tuple[str, dict[str, Any], dict[str, str]]:
    """Return the name, the options and the mistakes of a filled in form."""
    values = {**user_input, **user_input.get(SECTION_MORE, {})}
    values.pop(SECTION_MORE, None)
    name = values.pop(CONF_NAME).strip()
    for key in (CONF_DAYS_BACK, CONF_DAYS_AHEAD, CONF_REMINDER_MINUTES):
        if values.get(key) is not None:
            values[key] = int(values[key])
    for key in (CONF_INCLUDE, CONF_EXCLUDE):
        values[key] = [text for word in values.get(key, []) if (text := word.strip())]
    values.setdefault(CONF_NOTIFY_TARGETS, [])
    errors = {}
    if not name:
        errors[CONF_NAME] = "no_name"
    if not values.get(CONF_CALENDARS):
        errors[CONF_CALENDARS] = "no_calendar"
    return name, values, errors


def _new_token() -> str:
    return secrets.token_urlsafe(32)


class CalendarLinkConfigFlow(ConfigFlow, domain=DOMAIN):
    """Makes a link."""

    VERSION = 1

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> CalendarLinkOptionsFlow:
        """Return the settings."""
        return CalendarLinkOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the calendars."""
        errors: dict[str, str] = {}
        values = DEFAULTS
        if user_input is not None:
            name, options, errors = _read(user_input)
            password = options.pop(CONF_PASSWORD, None)
            if password and len(password) < MIN_LENGTH:
                errors["base"] = "short_password"
            if not errors:
                data = {CONF_TOKEN: _new_token()}
                if password:
                    data[CONF_PASSWORD_HASH] = await self.hass.async_add_executor_job(hash_password, password)
                return self.async_create_entry(title=name, data=data, options=options)
            values = {CONF_NAME: name, **options}
        return self.async_show_form(step_id="user", data_schema=_schema(values, new=True), errors=errors)

    @override
    async def async_on_create_entry(self, result: ConfigFlowResult) -> ConfigFlowResult:
        """Go on to the screen with the address, which works from this moment."""
        entry: CalendarLinkConfigEntry = result["result"]
        flow = await self.hass.config_entries.options.async_init(entry.entry_id, data={SHOW_LINK: True})
        # The frontend of 2026.12 starts a flow of its own instead of going on with this one.
        if entry.state is ConfigEntryState.LOADED:
            entry.runtime_data.show_link_until = self.hass.loop.time() + SHOW_LINK_SECONDS
        result["next_flow"] = (FlowType.OPTIONS_FLOW, flow["flow_id"])
        return result


class CalendarLinkOptionsFlow(OptionsFlow):
    """Shows the address, and changes the settings."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the menu, or right after setup the address."""
        if user_input and user_input.get(SHOW_LINK):
            return await self.async_step_link()
        entry: CalendarLinkConfigEntry = self.config_entry
        if entry.state is ConfigEntryState.LOADED:
            until, entry.runtime_data.show_link_until = entry.runtime_data.show_link_until, 0.0
            if self.hass.loop.time() < until:
                manager = self.hass.config_entries.options
                for flow in manager.async_progress_by_handler(self.handler, include_uninitialized=False):
                    if flow["flow_id"] != self.flow_id:
                        manager.async_abort(flow["flow_id"])
                return await self.async_step_link()
        return self.async_show_menu(step_id="init", menu_options=["link", "settings", "password", "new_link"])

    async def async_step_link(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show how to subscribe."""
        if user_input is not None:
            return self.async_create_entry(data=dict(self.config_entry.options))
        token = self.config_entry.data[CONF_TOKEN]
        address = async_address(self.hass, token)
        subscribe = async_address(self.hass, token, SUBSCRIBE_PATH)
        if address is None or subscribe is None:
            return self.async_show_form(step_id="no_address", data_schema=vol.Schema({}))
        name = quote(self.config_entry.title, safe="")
        return self.async_show_form(
            # Google and Outlook cannot send a password, so that screen leaves them out.
            step_id="link_password" if CONF_PASSWORD_HASH in self.config_entry.data else "link",
            data_schema=vol.Schema(
                {
                    vol.Optional("qr"): selector.QrCodeSelector(
                        selector.QrCodeSelectorConfig(
                            data=webcal(address), scale=5, error_correction_level=selector.QrErrorCorrectionLevel.MEDIUM
                        )
                    )
                }
            ),
            description_placeholders={
                "address": address,
                # Without a target, the frontend takes an address of Home Assistant for one of its own pages, and the
                # iPhone app stays in Home Assistant. The tags are put in here because texts may not hold any.
                "open_link": f'<a href="{subscribe}" target="_blank" rel="noopener">',
                "close_link": "</a>",
                "google": f"https://calendar.google.com/calendar/r?cid={quote(webcal(address), safe='')}",
                "outlook": f"https://outlook.live.com/calendar/0/addfromweb?url={quote(address, safe='')}&name={name}",
                "office": f"https://outlook.office.com/calendar/0/addfromweb?url={quote(address, safe='')}&name={name}",
            },
        )

    async def async_step_link_password(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Finish the screen of a link with a password."""
        return await self.async_step_link(user_input)

    async def async_step_password(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Set, change or remove the password."""
        errors: dict[str, str] = {}
        if user_input is not None:
            password = "" if user_input.get(CONF_REMOVE) else user_input.get(CONF_PASSWORD, "")
            # An empty field alone must not take the protection away.
            if not user_input.get(CONF_REMOVE) and len(password) < MIN_LENGTH:
                errors[CONF_PASSWORD] = "short_password"
            else:
                data = {CONF_TOKEN: self.config_entry.data[CONF_TOKEN]}
                if password:
                    data[CONF_PASSWORD_HASH] = await self.hass.async_add_executor_job(hash_password, password)
                self.hass.config_entries.async_update_entry(self.config_entry, data=data)
                return await self.async_step_link()
        fields: dict[vol.Marker, Any] = {vol.Optional(CONF_PASSWORD): PASSWORD}
        if CONF_PASSWORD_HASH in self.config_entry.data:
            fields[vol.Required(CONF_REMOVE, default=False)] = selector.BooleanSelector()
        return self.async_show_form(step_id="password", data_schema=vol.Schema(fields), errors=errors)

    async def async_step_no_address(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Try again once the user has set the external address."""
        return await self.async_step_link()

    async def async_step_settings(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change the settings."""
        errors: dict[str, str] = {}
        values = {CONF_NAME: self.config_entry.title, **self.config_entry.options}
        if user_input is not None:
            name, options, errors = _read(user_input)
            if not errors:
                self.hass.config_entries.async_update_entry(self.config_entry, title=name)
                return self.async_create_entry(data=options)
            values = {CONF_NAME: name, **options}
        return self.async_show_form(step_id="settings", data_schema=_schema(values), errors=errors)

    async def async_step_new_link(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Replace the address after a confirmation."""
        if user_input is None:
            return self.async_show_form(step_id="new_link", data_schema=vol.Schema({}))
        self.hass.config_entries.async_update_entry(
            self.config_entry, data={**self.config_entry.data, CONF_TOKEN: _new_token()}
        )
        self.hass.data[DATA_VISITORS].async_forget(self.config_entry.entry_id)
        return await self.async_step_link()

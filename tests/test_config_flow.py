"""Setup, the screen with the address, and the settings."""

import json
from pathlib import Path

import pytest
from aiohttp import BasicAuth
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core_config import async_process_ha_core_config
from homeassistant.data_entry_flow import FlowResultType

from custom_components.calendar_link.const import DOMAIN

from .common import TOKEN, FakeCalendar, add_calendars, add_link, day

FORM = {
    "name": " Kuka ",
    "calendars": ["calendar.kuka"],
    "reminder": "day_before",
    "reminder_time": "19:00:00",
    "more": {"details": False, "include": [" vegyes ", " "], "exclude": [], "days_back": 30, "days_ahead": 365},
}
OPTIONS = {
    "calendars": ["calendar.kuka"],
    "reminder": "day_before",
    "reminder_time": "19:00:00",
    "details": False,
    "include": ["vegyes"],
    "exclude": [],
    "days_back": 30,
    "days_ahead": 365,
    "notify_new_app": True,
    "notify_targets": [],
}


@pytest.fixture(autouse=True)
async def home(hass):
    """A home with a calendar and an external address."""
    await add_calendars(hass, FakeCalendar("Kuka", [day(2027, 1, 7, "Vegyes hulladék")]))
    await async_process_ha_core_config(hass, {"external_url": "https://ha.example.com"})


async def test_setup_ends_with_a_working_address(hass, hass_client_no_auth):
    """The address on the last screen works right away."""
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert flow["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], FORM)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Kuka"
    assert result["options"] == OPTIONS
    token = result["data"]["token"]
    assert len(token) == 43
    kind, flow_id = result["next_flow"]
    assert kind == "options_flow"
    link = hass.config_entries.options.async_get(flow_id)
    assert link["step_id"] == "link"
    (shown,) = [f for f in hass.config_entries.options._progress.values() if f.flow_id == flow_id]
    texts = shown.cur_step["description_placeholders"]
    assert texts["address"] == f"https://ha.example.com/api/calendar_link/{token}.ics"
    assert texts["google"].endswith(f"?cid=webcal%3A%2F%2Fha.example.com%2Fapi%2Fcalendar_link%2F{token}.ics")
    qr = next(iter(shown.cur_step["data_schema"].schema.values()))
    assert qr.config["data"] == f"webcal://ha.example.com/api/calendar_link/{token}.ics"
    client = await hass_client_no_auth()
    assert (await client.get(f"/api/calendar_link/{token}.ics")).status == 200
    path = f"/api/calendar_link/{token}/subscribe"
    # A new window: without it, the apps of Home Assistant never leave Home Assistant.
    assert texts["open_link"] == f'<a href="https://ha.example.com{path}" target="_blank" rel="noopener">'
    page = await (await client.get(path, headers={"Accept-Language": "hu-HU,hu;q=0.9"})).text()
    assert f'<a href="{qr.config["data"]}">Megnyitás a Naptárban</a>' in page
    assert "Open in Calendar" in await (await client.get(path)).text()
    assert (await client.get(f"/api/calendar_link/{TOKEN}/subscribe")).status == 404
    done = await hass.config_entries.options.async_configure(flow_id, {})
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].options == OPTIONS


async def test_frontend_that_starts_over(hass, freezer):
    """The frontend opens the settings anew after setup: it gets the address too, but only that once."""
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], FORM)
    options = hass.config_entries.options
    again = await options.async_init(result["result"].entry_id)
    assert again["step_id"] == "link"
    assert [f["flow_id"] for f in options.async_progress()] == [again["flow_id"]]
    options.async_abort(again["flow_id"])
    later = await options.async_init(result["result"].entry_id)
    assert later["type"] is FlowResultType.MENU


async def test_mistakes(hass):
    """An empty name or no calendar is explained, and what was typed stays."""
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {**FORM, "name": " ", "calendars": []})
    assert result["errors"] == {"name": "no_name", "calendars": "no_calendar"}
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], FORM)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def menu(hass, entry, step):
    """Open a step of the settings."""
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["type"] is FlowResultType.MENU
    return await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": step})


async def test_settings(hass):
    """Name and options change, the address does not."""
    entry = await add_link(hass, **{k: v for k, v in OPTIONS.items() if k != "calendars"}, reminder_minutes=15)
    result = await menu(hass, entry, "settings")
    # The frontend leaves emptied fields out: here the minutes and the words.
    more = {"details": False, "days_back": 30, "days_ahead": 365}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**FORM, "name": "Szemét", "reminder": "none", "more": more}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.title == "Szemét"
    assert entry.options == {**OPTIONS, "reminder": "none", "include": []}
    assert entry.data == {"token": TOKEN}


async def test_new_link(hass, hass_client_no_auth):
    """The old address stops, the new one works."""
    entry = await add_link(hass)
    client = await hass_client_no_auth()
    result = await menu(hass, entry, "new_link")
    assert entry.data["token"] == TOKEN
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    assert result["step_id"] == "link"
    assert (await client.get(f"/api/calendar_link/{TOKEN}.ics")).status == 404
    address = result["description_placeholders"]["address"]
    assert (await client.get(address.removeprefix("https://ha.example.com"))).status == 200


async def test_page_escapes_the_name(hass, hass_client_no_auth):
    """The name of a link cannot add anything to the page."""
    await add_link(hass, title="<script>alert(1)</script>")
    page = await (await (await hass_client_no_auth()).get(f"/api/calendar_link/{TOKEN}/subscribe")).text()
    assert "<script" not in page


async def test_no_external_address(hass):
    """Without an external address, the screen says what to do and can be tried again."""
    hass.config.external_url = None
    hass.config.internal_url = "http://192.168.1.5:8123"
    entry = await add_link(hass)
    result = await menu(hass, entry, "link")
    assert result["step_id"] == "no_address"
    await async_process_ha_core_config(hass, {"external_url": "https://ha.example.com"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["step_id"] == "link"


def test_translations_match():
    """Both languages have the same texts and placeholders."""
    folder = Path(__file__).parent.parent / "custom_components/calendar_link"

    def keys(node, path=""):
        if isinstance(node, dict):
            return {key for name, child in node.items() for key in keys(child, f"{path}/{name}")}
        return {path + "|" + ",".join(sorted(p.split("}")[0] for p in node.split("{")[1:]))}

    english = json.loads((folder / "strings.json").read_text())
    assert english == json.loads((folder / "translations/en.json").read_text())
    assert keys(english) == keys(json.loads((folder / "translations/hu.json").read_text()))


async def test_password(hass, hass_client_no_auth):
    """A password can be set at setup, changed and removed. Only a hash is kept."""
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    form = {**FORM, "more": {**FORM["more"], "password": "rövid"}}
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], form)
    assert result["errors"] == {"base": "short_password"}
    form["more"]["password"] = "árvíztűrő"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], form)
    entry = result["result"]
    assert "árvíztűrő" not in str([entry.data, entry.options])
    assert "password" not in entry.options
    link = hass.config_entries.options.async_get(result["next_flow"][1])
    assert link["step_id"] == "link_password"
    done = await hass.config_entries.options.async_configure(link["flow_id"], {})
    assert done["type"] is FlowResultType.CREATE_ENTRY

    client = await hass_client_no_auth()
    url = f"/api/calendar_link/{entry.data['token']}.ics"

    async def status(password):
        return (await client.get(url, auth=BasicAuth("bárki", password, "utf-8"))).status

    assert (await client.get(url)).status == 401
    assert await status("árvíztűrő") == 200
    entry.runtime_data.show_link_until = 0
    result = await menu(hass, entry, "password")
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"password": "1234567"})
    assert result["errors"] == {"password": "short_password"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"password": "új jelszó"})
    assert result["step_id"] == "link_password"
    await hass.async_block_till_done()
    assert await status("árvíztűrő") == 401
    assert await status("új jelszó") == 200

    # A new address keeps the password.
    result = await menu(hass, entry, "new_link")
    await hass.config_entries.options.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    url = f"/api/calendar_link/{entry.data['token']}.ics"
    assert (await client.get(url)).status == 401

    result = await menu(hass, entry, "password")
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["errors"] == {"password": "short_password"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"remove": True})
    assert result["step_id"] == "link"
    await hass.async_block_till_done()
    assert (await client.get(url)).status == 200

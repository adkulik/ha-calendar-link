"""What an app gets when it fetches a link."""

import asyncio
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.calendar import CalendarEvent
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.core import CoreState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from icalendar import Calendar

from custom_components.calendar_link.diagnostics import async_get_config_entry_diagnostics

from .common import TOKEN, URL, FakeCalendar, add_calendars, add_link, day, timed

ZONE = ZoneInfo("Europe/Budapest")
SENSOR = "sensor.kuka_last_fetched"


@pytest.fixture(autouse=True)
def now(freezer: FrozenDateTimeFactory):
    """Stop the clock."""
    freezer.move_to("2026-12-28 12:00:00+01:00")
    return freezer


@pytest.fixture
def waste():
    """A waste calendar."""
    return FakeCalendar(
        "Kuka",
        [
            day(2027, 1, 7, "Vegyes hulladék", description="titok", location="ház"),
            day(2027, 1, 22, "Szelektív hulladék"),
        ],
    )


async def names(response):
    """Return the names of the events in an answer."""
    assert response.status == 200
    return [str(e["SUMMARY"]) for e in Calendar.from_ical(await response.text()).walk("VEVENT")]


async def test_fetch(hass, hass_client_no_auth, waste):
    """No sign-in is needed, only the address."""
    await add_calendars(hass, waste)
    await add_link(hass)
    client = await hass_client_no_auth()
    response = await client.get(URL)
    assert response.headers["Content-Type"] == "text/calendar; charset=utf-8"
    assert response.headers["Cache-Control"] == "private, no-cache"
    text = await response.text()
    assert "titok" not in text
    assert "ház" not in text
    assert await names(response) == ["Vegyes hulladék", "Szelektív hulladék"]


async def test_wrong_requests(hass, hass_client_no_auth, waste):
    """Wrong addresses look all the same, and nothing can be changed."""
    await add_calendars(hass, waste)
    entry = await add_link(hass)
    client = await hass_client_no_auth()
    for path in ("x", "%C3%A1rv%C3%ADz", TOKEN[:-1], TOKEN + "t", "%00"):
        assert (await client.get(f"/api/calendar_link/{path}.ics")).status == 404
    for method in ("post", "put", "delete", "patch"):
        assert (await getattr(client, method)(URL)).status == 405
    assert (await client.head(URL)).status == 200
    assert hass.states.get(SENSOR).state == "unknown"
    assert await hass.config_entries.async_remove(entry.entry_id)
    assert (await client.get(URL)).status == 404


async def test_not_modified(hass, hass_client_no_auth, waste, now):
    """An app that has the events already gets a short answer."""
    await add_calendars(hass, waste)
    await add_link(hass)
    client = await hass_client_no_auth()
    first = await client.get(URL)
    now.tick(timedelta(hours=1))
    # The waste integration gives new random ids at each update.
    waste.events = [CalendarEvent(e.start, e.end, e.summary, uid="new") for e in waste.events]
    second = await client.get(URL, headers={"If-None-Match": first.headers["ETag"]})
    assert second.status == 304
    waste.events = waste.events[:1]
    third = await client.get(URL, headers={"If-None-Match": first.headers["ETag"]})
    assert await names(third) == ["Vegyes hulladék"]
    assert "DTSTAMP:20261228T120000Z" in await third.text()


async def test_options(hass, hass_client_no_auth, waste):
    """Several calendars, words, details, range and reminders."""
    start = datetime(2027, 1, 7, 9, tzinfo=ZONE)
    family = FakeCalendar("Család", [timed(start, start + timedelta(hours=1), "Fogorvos"), day(2028, 6, 1, "Messze")])
    await add_calendars(hass, waste, family)
    await add_link(
        hass,
        ["calendar.kuka", "calendar.csalad"],
        details=True,
        include=["HULLADÉK", "fog", " "],
        exclude=["szelektív"],
        reminder="day_before",
        reminder_time="18:30:00",
        reminder_minutes=60,
    )
    client = await hass_client_no_auth()
    response = await client.get(URL)
    assert await names(response) == ["Vegyes hulladék", "Fogorvos"]
    text = await response.text()
    assert "DESCRIPTION:titok" in text
    assert "TRIGGER:-PT5H30M" in text
    assert "TRIGGER:-PT1H\r" in text


async def test_starting(hass, hass_client_no_auth, waste):
    """A restart must not empty the phones."""
    await add_calendars(hass, waste)
    await add_link(hass)
    client = await hass_client_no_auth()
    hass.set_state(CoreState.starting)
    response = await client.get(URL)
    assert response.status == 503
    assert response.headers["Retry-After"]
    assert not ir.async_get(hass).issues
    hass.set_state(CoreState.running)
    assert (await client.get(URL)).status == 200


async def test_not_set_up_yet(hass, hass_client_no_auth, waste):
    """While a link is reloading, its address is busy, not gone."""
    await add_calendars(hass, waste)
    entry = await add_link(hass)
    client = await hass_client_no_auth()
    entry.mock_state(hass, ConfigEntryState.SETUP_IN_PROGRESS)
    assert (await client.get(URL)).status == 503
    entry.mock_state(hass, ConfigEntryState.LOADED)
    assert (await client.get(URL)).status == 200
    await hass.config_entries.async_set_disabled_by(entry.entry_id, ConfigEntryDisabler.USER)
    assert (await client.get(URL)).status == 404


async def test_removed_while_reading(hass, hass_client_no_auth, waste):
    """A late failure does not report a link that is gone."""
    await add_calendars(hass, waste)
    entry = await add_link(hass, ["calendar.kuka", "calendar.nincs"])
    reading, go_on = asyncio.Event(), asyncio.Event()

    async def slow(*_):
        reading.set()
        await go_on.wait()
        return []

    waste.async_get_events = slow
    client = await hass_client_no_auth()
    request = asyncio.create_task(client.get(URL))
    await reading.wait()
    await hass.config_entries.async_remove(entry.entry_id)
    go_on.set()
    assert (await request).status == 503
    assert not ir.async_get(hass).issues


@pytest.mark.parametrize("kind", ["error", "crash", "unavailable"])
async def test_failing_calendar(hass, hass_client_no_auth, waste, now, kind):
    """One failing calendar holds back the whole link, and is reported after an hour."""
    other = FakeCalendar("Más", [day(2027, 1, 7, "Más")])
    await add_calendars(hass, waste, other)
    entry = await add_link(hass, ["calendar.kuka", "calendar.mas"])
    client = await hass_client_no_auth()
    if kind == "unavailable":
        waste._attr_available = False
        waste.async_write_ha_state()
    else:
        waste.error = HomeAssistantError("x") if kind == "error" else ValueError("x")
    issues = ir.async_get(hass)
    issue = ("calendar_link", f"calendar_unavailable_{entry.entry_id}")
    assert (await client.get(URL)).status == 503
    assert issue not in issues.issues
    assert hass.states.get(SENSOR).state == "unknown"
    now.tick(timedelta(hours=1))
    assert (await client.get(URL)).status == 503
    assert issues.issues[issue].translation_placeholders == {"link": "Kuka", "calendars": "calendar.kuka"}
    waste.error = None
    waste._attr_available = True
    assert (await client.get(URL)).status == 200
    assert issue not in issues.issues


async def test_deleted_calendar(hass, hass_client_no_auth, waste):
    """A calendar that is gone is reported at once."""
    await add_calendars(hass, waste)
    entry = await add_link(hass, ["calendar.kuka", "calendar.nincs"])
    client = await hass_client_no_auth()
    assert (await client.get(URL)).status == 503
    assert ("calendar_link", f"calendar_unavailable_{entry.entry_id}") in ir.async_get(hass).issues
    assert await hass.config_entries.async_remove(entry.entry_id)
    assert not ir.async_get(hass).issues


async def test_renamed_calendar(hass, hass_client_no_auth, waste):
    """A new entity ID does not break the link."""
    await add_calendars(hass, waste)
    entry = await add_link(hass)
    client = await hass_client_no_auth()
    for old, new in (("calendar.kuka", "calendar.szemet"), ("calendar.szemet", "calendar.hulladek")):
        er.async_get(hass).async_update_entity(old, new_entity_id=new)
        await hass.async_block_till_done()
        assert entry.options["calendars"] == [new]
        assert (await client.get(URL)).status == 200


async def test_sensor(hass, hass_client_no_auth, waste, now):
    """The last fetch is visible, also after a reload."""
    await add_calendars(hass, waste)
    entry = await add_link(hass)
    assert hass.states.get(SENSOR).state == "unknown"
    client = await hass_client_no_auth()
    await client.get(URL, headers={"User-Agent": "iOS/20.1 (23B85) dataaccessd/1.0"})
    state = hass.states.get(SENSOR)
    assert state.state == "2026-12-28T11:00:00+00:00"
    assert state.attributes["app"] == "Apple"
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(SENSOR).state == "2026-12-28T11:00:00+00:00"
    now.tick(60)
    await client.get(URL, headers={"User-Agent": "Google-Calendar-Importer"})
    assert hass.states.get(SENSOR).attributes["app"] == "Google"


async def test_secret_stays_secret(hass, hass_client_no_auth, waste, caplog):
    """The address is not in the log, the states or the diagnostics."""
    caplog.set_level(logging.DEBUG, logger="custom_components.calendar_link")
    await add_calendars(hass, waste)
    entry = await add_link(hass)
    client = await hass_client_no_auth()
    await client.get(URL)
    waste.error = ValueError("x")
    await client.get(URL)
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["options"]["calendars"] == ["calendar.kuka"]
    ours = [r.getMessage() for r in caplog.records if r.name.startswith("custom_components")]
    assert TOKEN not in str([diagnostics, ours, [state.as_dict() for state in hass.states.async_all()]])


async def test_two_links(hass, hass_client_no_auth, waste):
    """Each link has its own address."""
    await add_calendars(hass, waste)
    await add_link(hass)
    second = await add_link(hass, title="Csak szelektív", token="u" * 43, include=["szelektív"])
    client = await hass_client_no_auth()
    assert len(await names(await client.get(URL))) == 2
    other = f"/api/calendar_link/{'u' * 43}.ics"
    assert await names(await client.get(other)) == ["Szelektív hulladék"]
    assert await hass.config_entries.async_remove(second.entry_id)
    assert (await client.get(other)).status == 404
    assert (await client.get(URL)).status == 200

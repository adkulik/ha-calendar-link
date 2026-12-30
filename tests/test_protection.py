"""Passwords, and notifications about new apps."""

import asyncio
import base64
from collections import Counter

import pytest
from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntryState
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.calendar_link import password as pw
from custom_components.calendar_link.const import DOMAIN
from custom_components.calendar_link.diagnostics import async_get_config_entry_diagnostics

from .common import TOKEN, URL, FakeCalendar, add_calendars, add_link, day

IPHONE = {"User-Agent": "iOS/20.1 (23B85) dataaccessd/1.0"}
GOOGLE = {"User-Agent": "Mozilla/5.0 (compatible; Google-Calendar-Importer/1.0)"}


@pytest.fixture(autouse=True)
async def calendar(hass):
    """A home with a calendar."""
    await add_calendars(hass, FakeCalendar("Kuka", [day(2027, 1, 7, "Vegyes hulladék")]))


def basic(text):
    """Return the header with a name and a password."""
    return {"Authorization": "Basic " + base64.b64encode(text).decode()}


async def protected(hass, password="nagyon titkos"):
    """Add a link with a password."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Kuka",
        data={"token": TOKEN, "password_hash": pw.hash_password(password)},
        options={"calendars": ["calendar.kuka"]},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def notes(hass):
    """Return the texts of the notifications in Home Assistant."""
    found = persistent_notification._async_get_or_create_notifications(hass)
    return [note["message"] for key, note in found.items() if key.startswith("calendar_link")]


async def test_password_is_needed(hass, hass_client_no_auth):
    """Without the right password there is nothing to see, whatever is sent."""
    entry = await protected(hass)
    client = await hass_client_no_auth()
    response = await client.get(URL)
    assert response.status == 401
    assert response.headers["WWW-Authenticate"].startswith("Basic ")
    assert "Vegyes" not in await response.text()
    wrong = [
        basic(b"x:rossz"),
        basic(b"nagyon titkos"),
        basic(b"x:"),
        basic(b"\xff:\xff"),
        {"Authorization": "Basic !!!"},
        {"Authorization": "Basic"},
        {"Authorization": "Bearer nagyon titkos"},
        {"Authorization": "Bearer"},
    ]
    for headers in wrong:
        assert (await client.get(URL, headers=headers)).status == 401, headers
        assert (await client.head(URL, headers=headers)).status == 401, headers
    assert hass.states.get("sensor.kuka_last_fetched").state == "unknown"
    assert not notes(hass)
    assert (await client.get(URL, headers=basic(b"x:nagyon titkos"))).status == 200
    assert (await client.get(URL.replace("ttt", "ttu"))).status == 404
    entry.mock_state(hass, ConfigEntryState.SETUP_IN_PROGRESS)
    assert (await client.get(URL)).status == 401
    entry.mock_state(hass, ConfigEntryState.LOADED)
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert entry.data["password_hash"] not in str(diagnostics)


async def test_guessing_is_stopped(hass, hass_client_no_auth, monkeypatch):
    """After many wrong passwords even the right one has to wait. A missing one does not count."""
    monkeypatch.setattr(pw, "WINDOW", 0.4)
    await protected(hass)
    client = await hass_client_no_auth()
    for _ in range(pw.MAX_WRONG + 5):
        assert (await client.get(URL)).status == 401
    for _ in range(pw.MAX_WRONG):
        pw_status = (await client.get(URL, headers=basic(b"x:rossz"))).status
        assert pw_status in (401, 429)
    monkeypatch.setattr(pw, "WINDOW", 900)
    for _ in range(pw.MAX_WRONG):
        await client.get(URL, headers=basic(b"x:rossz"))
    right = basic(b"x:nagyon titkos")
    response = await client.get(URL, headers=right)
    assert response.status == 429
    assert response.headers["Retry-After"]
    monkeypatch.setattr(pw, "WINDOW", 0)
    assert (await client.get(URL, headers=right)).status == 200


async def test_guessing_in_parallel_is_stopped(hass, hass_client_no_auth):
    """Passwords sent at the same time count one by one, and right ones do not get in each other's way."""
    await protected(hass)
    client = await hass_client_no_auth()

    async def statuses(headers):
        responses = await asyncio.gather(*(client.get(URL, headers=headers) for _ in range(3 * pw.MAX_WRONG)))
        return Counter(response.status for response in responses)

    assert await statuses(basic(b"x:nagyon titkos")) == {200: 3 * pw.MAX_WRONG}
    assert await statuses(basic(b"x:rossz")) == {401: pw.MAX_WRONG, 429: 2 * pw.MAX_WRONG}


async def test_new_app(hass, hass_client_no_auth, hass_storage):
    """Each app is reported once, in the language of the home, also after a reload."""
    hass.config.language = "hu"
    await async_setup_component(hass, "notify", {})
    calls = async_mock_service(hass, "notify", "send_message")
    entry = await add_link(hass, notify_targets=["notify.telefon"])
    client = await hass_client_no_auth()
    for headers in (IPHONE, IPHONE, GOOGLE, IPHONE):
        assert (await client.get(URL, headers=headers)).status == 200
    await hass.async_block_till_done(wait_background_tasks=True)
    assert sorted(n.split(": ")[1].split(".")[0] for n in notes(hass)) == ["Apple", "Google"]
    assert "„Kuka”" in notes(hass)[0]
    assert [call.data["entity_id"] for call in calls] == ["notify.telefon"] * 2
    assert TOKEN not in str([notes(hass), [call.data for call in calls]])
    await hass.config_entries.async_reload(entry.entry_id)
    await client.get(URL, headers=IPHONE)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(calls) == 2


async def test_failing_phone(hass, hass_client_no_auth):
    """The calendar is served even if the notification cannot be sent."""
    await add_link(hass, notify_targets=["notify.nincs"])
    client = await hass_client_no_auth()
    assert (await client.get(URL, headers=IPHONE)).status == 200
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(notes(hass)) == 1


async def test_switched_off_and_strange_names(hass, hass_client_no_auth):
    """No notification if it is off. What an app calls itself is only a short name, and there is an end to new names."""
    entry = await add_link(hass, notify_new_app=False)
    client = await hass_client_no_auth()
    await client.get(URL, headers=IPHONE)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not notes(hass)
    hass.config_entries.async_update_entry(entry, options={**entry.options, "notify_new_app": True})
    await hass.async_block_till_done()
    await client.get(URL, headers={"User-Agent": "[katt](http://x.y) <b>{link}</b>/1"})
    await hass.async_block_till_done(wait_background_tasks=True)
    (note,) = notes(hass)
    assert note.startswith("Other (katthttp) has")
    for number in range(40):
        await client.get(URL, headers={"User-Agent": f"app{number}/1"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(notes(hass)) < 25


async def test_forgotten_with_the_link(hass, hass_client_no_auth):
    """A removed link leaves nothing behind."""
    entry = await add_link(hass)
    client = await hass_client_no_auth()
    await client.get(URL, headers=IPHONE)
    visitors = hass.data["calendar_link_visitors"]
    assert visitors._apps == {entry.entry_id: ["Apple"]}
    await hass.config_entries.async_remove(entry.entry_id)
    assert visitors._apps == {}

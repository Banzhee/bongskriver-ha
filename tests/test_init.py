"""Failsafe: oppsett og drift når serveren er nede, henger eller kommer tilbake."""

from __future__ import annotations

from datetime import timedelta

import aiohttp
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import CoreState, HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.bongskriver.const import SCAN_INTERVAL

from .conftest import URL, mock_down, mock_server

SWITCH = "switch.bongskriver_morning_receipt"
CONNECTION = "binary_sensor.bongskriver_connection"
ALL_ENTITIES = (
    SWITCH,
    "time.bongskriver_print_time",
    "button.bongskriver_print_receipt",
    "button.bongskriver_print_shopping_list",
    "sensor.bongskriver_next_print",
    "sensor.bongskriver_last_print",
    "binary_sensor.bongskriver_print_problem",
    "image.bongskriver_last_receipt",
    "todo.bongskriver_shopping_list",
)


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    # HA legger et tilfeldig brøkdelssekund på intervallet.
    freezer.tick(SCAN_INTERVAL + timedelta(seconds=1))
    async_fire_time_changed(hass)
    # Koordinatoren henter i en bakgrunnsoppgave.
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_setup(hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker) -> None:
    mock_server(aioclient_mock)
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(SWITCH).state == STATE_ON
    assert hass.states.get(CONNECTION).state == STATE_ON
    assert hass.states.get("time.bongskriver_print_time").state == "06:30:00"
    assert hass.states.get("sensor.bongskriver_next_print").state == "2026-12-13T05:30:00+00:00"
    assert hass.states.get("binary_sensor.bongskriver_print_problem").state == STATE_OFF
    assert hass.states.get("todo.bongskriver_shopping_list").state == "2"
    for entity_id in ALL_ENTITIES:
        assert hass.states.get(entity_id).state != STATE_UNAVAILABLE, entity_id

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


@pytest.mark.parametrize(
    "exc",
    [aiohttp.ClientConnectorError(None, OSError(61, "Connection refused")), TimeoutError(), aiohttp.ServerDisconnectedError()],
    ids=["refused", "timeout", "disconnected"],
)
async def test_setup_while_server_down(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    exc: BaseException,
) -> None:
    """Oppsettet skal lykkes og ikke vente: entitetene er utilgjengelige til serveren svarer."""
    mock_down(aioclient_mock, exc)
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    for entity_id in ALL_ENTITIES:
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE, entity_id
    assert hass.states.get(CONNECTION).state == STATE_OFF

    aioclient_mock.clear_requests()
    mock_server(aioclient_mock)
    await tick(hass, freezer)
    assert hass.states.get(SWITCH).state == STATE_ON
    assert hass.states.get(CONNECTION).state == STATE_ON


async def test_disconnect_and_recover(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    mock_server(aioclient_mock)
    await setup(hass, entry)
    assert hass.states.get(SWITCH).state == STATE_ON

    mock_down(aioclient_mock, TimeoutError())
    for _ in range(5):
        await tick(hass, freezer)
        assert hass.states.get(SWITCH).state == STATE_UNAVAILABLE
        assert hass.states.get(CONNECTION).state == STATE_OFF
    assert hass.state is CoreState.running
    # Feilen logges én gang, ikke hvert 30. sekund.
    assert caplog.text.count("Error fetching bongskriver data") == 1

    aioclient_mock.clear_requests()
    mock_server(aioclient_mock)
    await tick(hass, freezer)
    assert hass.states.get(SWITCH).state == STATE_ON
    assert hass.states.get(CONNECTION).state == STATE_ON
    assert "Fetching bongskriver data recovered" in caplog.text


async def test_garbage_response(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory
) -> None:
    """Serveren svarer, men med noe uventet (f.eks. en feilside fra Caddy)."""
    mock_server(aioclient_mock)
    await setup(hass, entry)
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/healthz", text="<html>502 Bad Gateway</html>", status=502)
    aioclient_mock.get(f"{URL}/api/status", text="<html>502 Bad Gateway</html>", status=502)
    aioclient_mock.get(f"{URL}/api/schedule", text="ikke json")
    aioclient_mock.get(f"{URL}/api/shopping", json=["feil", "form"])
    await tick(hass, freezer)
    assert hass.states.get(SWITCH).state == STATE_UNAVAILABLE
    assert hass.states.get(CONNECTION).state == STATE_OFF


async def test_odd_but_valid_data(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    """Manglende eller rare felter gir «ukjent», ikke unntak."""
    mock_server(
        aioclient_mock,
        status={"last_result": "tull", "has_last_png": False},
        schedule={"enabled": "ja", "time": "25:99", "next_run": "ikke en dato"},
        shopping={"items": [{"id": 1}, "x", {"id": "ok", "text": "Egg"}]},
    )
    await setup(hass, entry)
    assert hass.states.get(SWITCH).state == "unknown"
    assert hass.states.get("time.bongskriver_print_time").state == "unknown"
    assert hass.states.get("sensor.bongskriver_next_print").state == "unknown"
    assert hass.states.get("sensor.bongskriver_last_print").state == "unknown"
    assert hass.states.get("binary_sensor.bongskriver_print_problem").state == "unknown"
    assert hass.states.get("todo.bongskriver_shopping_list").state == "1"


async def test_auth_failure_starts_reauth(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{URL}/healthz", json={"ok": True, "version": "0.1.0"})
    for path in ("/api/status", "/api/schedule", "/api/shopping"):
        aioclient_mock.get(f"{URL}{path}", status=401)
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(SWITCH).state == STATE_UNAVAILABLE
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]


async def test_norwegian_entity_ids(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    """Med Home Assistant på norsk får entitetene norske navn og ID-er (som i README)."""
    hass.config.language = "nb"
    mock_server(aioclient_mock)
    await setup(hass, entry)
    state = hass.states.get("switch.bongskriver_morgenbong")
    assert state.attributes["friendly_name"] == "Bongskriver Morgenbong"
    for entity_id in (
        "time.bongskriver_utskriftstid",
        "button.bongskriver_skriv_ut_bongen",
        "button.bongskriver_skriv_ut_handlelisten",
        "todo.bongskriver_handleliste",
        "sensor.bongskriver_neste_utskrift",
        "sensor.bongskriver_siste_utskrift",
        "binary_sensor.bongskriver_utskriftsfeil",
        "binary_sensor.bongskriver_tilkobling",
        "image.bongskriver_siste_bong",
    ):
        assert hass.states.get(entity_id) is not None, entity_id

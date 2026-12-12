"""Brytere, knapper, handleliste, bilde og handlinger, også når serveren feiler."""

from __future__ import annotations

from http import HTTPStatus

import aiohttp
from homeassistant.const import STATE_OFF
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.bongskriver.const import DOMAIN

from .conftest import PNG, SCHEDULE, SHOPPING, URL, mock_down, mock_server
from .test_init import setup

SWITCH = "switch.bongskriver_morning_receipt"
TODO = "todo.bongskriver_shopping_list"
PRINT = "button.bongskriver_print_receipt"


def last_call(aioclient_mock: AiohttpClientMocker, method: str) -> tuple:
    return next(c for c in reversed(aioclient_mock.mock_calls) if c[0] == method)


@pytest.fixture
async def loaded(hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker) -> MockConfigEntry:
    mock_server(aioclient_mock)
    await setup(hass, entry)
    return entry


async def test_switch(hass: HomeAssistant, loaded, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(f"{URL}/api/schedule", json={**SCHEDULE, "enabled": False, "next_run": None})
    await hass.services.async_call("switch", "turn_off", {"entity_id": SWITCH}, blocking=True)
    assert last_call(aioclient_mock, "POST")[2] == {"enabled": False}
    # Oppdateres med en gang fra svaret, uten å vente på neste henting.
    assert hass.states.get(SWITCH).state == STATE_OFF
    assert hass.states.get("sensor.bongskriver_next_print").state == "unknown"


async def test_time(hass: HomeAssistant, loaded, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(f"{URL}/api/schedule", json={**SCHEDULE, "time": "07:15"})
    await hass.services.async_call(
        "time", "set_value", {"entity_id": "time.bongskriver_print_time", "time": "07:15:00"}, blocking=True
    )
    assert last_call(aioclient_mock, "POST")[2] == {"time": "07:15"}
    assert hass.states.get("time.bongskriver_print_time").state == "07:15:00"


async def test_print_button(hass: HomeAssistant, loaded, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(f"{URL}/api/print", json={"ok": True, "message": "Sendt til 10.2.0.129:9100."})
    await hass.services.async_call("button", "press", {"entity_id": PRINT}, blocking=True)
    assert last_call(aioclient_mock, "POST")[1].path == "/api/print"


async def test_print_button_printer_error(hass: HomeAssistant, loaded, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(
        f"{URL}/api/print", status=502, json={"ok": False, "message": "Skriveren svarer ikke på 10.2.0.129:9100."}
    )
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call("button", "press", {"entity_id": PRINT}, blocking=True)
    assert err.value.translation_key == "command_failed"
    assert "Skriveren svarer ikke" in err.value.translation_placeholders["error"]


@pytest.mark.parametrize("exc", [aiohttp.ClientConnectionError("nede"), TimeoutError()])
async def test_commands_while_server_down(
    hass: HomeAssistant, loaded, aioclient_mock: AiohttpClientMocker, exc: BaseException
) -> None:
    """Knapper og handlinger gir en feilmelding, Home Assistant fortsetter som før."""
    mock_down(aioclient_mock, exc)
    calls = [
        ("button", "press", {"entity_id": PRINT}),
        ("button", "press", {"entity_id": "button.bongskriver_print_shopping_list"}),
        ("switch", "turn_off", {"entity_id": SWITCH}),
        ("todo", "add_item", {"entity_id": TODO, "item": "Egg"}),
        (DOMAIN, "print_note", {"text": "Hei"}),
        (DOMAIN, "set_schedule", {"enabled": False}),
    ]
    for domain, service, data in calls:
        with pytest.raises(HomeAssistantError) as err:
            await hass.services.async_call(domain, service, data, blocking=True)
        assert err.value.translation_key == "cannot_connect", (domain, service)
    assert hass.state is CoreState.running


async def test_shopping_list(hass: HomeAssistant, loaded, aioclient_mock: AiohttpClientMocker) -> None:
    items = SHOPPING["items"]
    egg = {"id": "c3", "text": "Egg", "added": "2026-12-12T16:00:00+01:00", "by": "Home Assistant"}

    response = await hass.services.async_call(
        "todo", "get_items", {"entity_id": TODO}, blocking=True, return_response=True
    )
    listed = response[TODO]["items"]
    assert [i["summary"] for i in listed] == ["Melk", "Brød"]
    assert listed[0]["description"] == "Fra Kari"

    aioclient_mock.post(f"{URL}/api/shopping", json={"ok": True, "added": 1, "items": [*items, egg]})
    await hass.services.async_call("todo", "add_item", {"entity_id": TODO, "item": "Egg"}, blocking=True)
    assert last_call(aioclient_mock, "POST")[2] == {"items": ["Egg"], "by": "Home Assistant"}
    assert hass.states.get(TODO).state == "3"

    # Huke av = fjerne fra Bongskriver-listen.
    aioclient_mock.delete(f"{URL}/api/shopping/a1", json={"ok": True, "items": [items[1], egg]})
    await hass.services.async_call(
        "todo", "update_item", {"entity_id": TODO, "item": "Melk", "status": "completed"}, blocking=True
    )
    assert last_call(aioclient_mock, "DELETE")[1].path == "/api/shopping/a1"
    assert hass.states.get(TODO).state == "2"

    aioclient_mock.delete(f"{URL}/api/shopping/b2", json={"ok": True, "items": [egg]})
    await hass.services.async_call("todo", "remove_item", {"entity_id": TODO, "item": ["Brød"]}, blocking=True)
    assert hass.states.get(TODO).state == "1"


async def test_print_shopping_list(hass: HomeAssistant, loaded, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(f"{URL}/api/shopping/print", json={"ok": True, "message": "Skrevet ut.", "items": []})
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.bongskriver_print_shopping_list"}, blocking=True
    )
    assert last_call(aioclient_mock, "POST")[2] == {"clear": True}
    assert hass.states.get(TODO).state == "0"


async def test_print_note_service(hass: HomeAssistant, loaded, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(f"{URL}/api/note", json={"ok": True, "message": "Sendt til 10.2.0.129:9100."})
    response = await hass.services.async_call(
        DOMAIN,
        "print_note",
        {"text": "Middag kl. 18!", "size": "stor", "symbol": "hjerte", "sender": "Pappa"},
        blocking=True,
        return_response=True,
    )
    assert response == {"message": "Sendt til 10.2.0.129:9100."}
    assert last_call(aioclient_mock, "POST")[2] == {"text": "Middag kl. 18!", "size": "stor", "symbol": "hjerte", "from": "Pappa"}


async def test_set_schedule_service(hass: HomeAssistant, loaded, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(f"{URL}/api/schedule", json={**SCHEDULE, "time": "07:00", "days": [0, 4]})
    await hass.services.async_call(
        DOMAIN, "set_schedule", {"time": "07:00", "days": ["fri", "mon"], "enabled": True}, blocking=True
    )
    assert last_call(aioclient_mock, "POST")[2] == {"enabled": True, "time": "07:00", "days": [0, 4]}


async def test_services_validation(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    import voluptuous as vol

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "set_schedule", {}, blocking=True)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(DOMAIN, "print_note", {"text": "Hei", "config_entry_id": "finnes-ikke"}, blocking=True)
    assert err.value.translation_key == "entry_not_found"

    await hass.config_entries.async_unload(loaded.entry_id)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(DOMAIN, "print_note", {"text": "Hei"}, blocking=True)
    assert err.value.translation_key == "entry_not_loaded"


async def test_last_receipt_image(hass: HomeAssistant, loaded, aioclient_mock: AiohttpClientMocker, hass_client) -> None:
    client = await hass_client()
    resp = await client.get("/api/image_proxy/image.bongskriver_last_receipt")
    assert resp.status == HTTPStatus.OK
    assert await resp.read() == PNG

    # Serveren nede: forrige bilde vises fortsatt.
    mock_down(aioclient_mock, aiohttp.ClientConnectionError())
    entity = hass.data["image"].get_entity("image.bongskriver_last_receipt")
    entity._image_time = None  # tving ny henting
    assert await entity.async_image() == PNG


async def test_diagnostics_redacts_token(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    from custom_components.bongskriver.diagnostics import async_get_config_entry_diagnostics

    diag = await async_get_config_entry_diagnostics(hass, loaded)
    assert diag["entry"]["api_token"] == "**REDACTED**"
    assert diag["data"]["version"] == "0.1.0"

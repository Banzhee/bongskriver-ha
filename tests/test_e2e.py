"""Ende-til-ende mot en ekte Bongskriver. Hoppes over uten BONGSKRIVER_E2E_URL.

Start en Bongskriver med egen datamappe (standardoppsettet skriver til fil, ikke til skriveren),
med API-nøkkel og passord:

    BONGSKRIVER_DATA=/tmp/bs-e2e BONGSKRIVER_TOKEN=e2e-token BONGSKRIVER_PASSWORD=e2e-pass \\
        uv run bongskriver --port 8099

Kjør så:

    BONGSKRIVER_E2E_URL=http://127.0.0.1:8099 BONGSKRIVER_E2E_TOKEN=e2e-token pytest tests/test_e2e.py

En TCP-mellomstasjon mellom Home Assistant og serveren «klipper kabelen» underveis: først
avvises tilkoblingen, så godtas den uten at noe svar kommer (som en server som henger).
"""

from __future__ import annotations

import asyncio
from http import HTTPStatus
import os
import time

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
import pytest
from yarl import URL

from custom_components.bongskriver.const import DOMAIN

E2E_URL = os.environ.get("BONGSKRIVER_E2E_URL", "")
E2E_TOKEN = os.environ.get("BONGSKRIVER_E2E_TOKEN", "")

pytestmark = pytest.mark.skipif(not E2E_URL, reason="BONGSKRIVER_E2E_URL er ikke satt")

SWITCH = "switch.bongskriver_morning_receipt"
TIME = "time.bongskriver_print_time"
TODO = "todo.bongskriver_shopping_list"
CONNECTION = "binary_sensor.bongskriver_connection"
PRINT = "button.bongskriver_print_receipt"
IMAGE = "image.bongskriver_last_receipt"


class Proxy:
    """TCP-videresending til Bongskriver som kan avvise eller henge på kommando."""

    def __init__(self, host: str, port: int) -> None:
        self.target = (host, port)
        self.port = 0
        self.mode = "up"
        self._server: asyncio.Server | None = None
        self._transports: set[asyncio.Transport] = set()
        self._tasks: set[asyncio.Task] = set()
        self._release = asyncio.Event()

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", self.port)
        self.port = self._server.sockets[0].getsockname()[1]

    async def _listen(self, on: bool) -> None:
        if on and self._server is None:
            await self.start()
        elif not on and self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def set_mode(self, mode: str) -> None:
        """up | refuse | blackhole. Bryter alle åpne tilkoblinger (også de aiohttp gjenbruker)."""
        self.mode = mode
        for transport in list(self._transports):
            transport.abort()
        self._transports.clear()
        await self._listen(mode != "refuse")

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        self._tasks.add(task)
        self._transports.add(writer.transport)
        try:
            if self.mode == "blackhole":
                await self._release.wait()
                return
            up_reader, up_writer = await asyncio.open_connection(*self.target)
            self._transports.add(up_writer.transport)

            async def pipe(src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
                try:
                    while data := await src.read(65536):
                        dst.write(data)
                        await dst.drain()
                except ConnectionError:
                    pass
                finally:
                    dst.transport.abort()

            await asyncio.gather(pipe(reader, up_writer), pipe(up_reader, writer))
        except OSError:
            pass
        finally:
            writer.transport.abort()
            self._tasks.discard(task)

    async def stop(self) -> None:
        self._release.set()
        await self.set_mode("refuse")
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)


async def _press(hass: HomeAssistant, entity_id: str) -> None:
    await hass.services.async_call("button", "press", {"entity_id": entity_id}, blocking=True)


async def test_end_to_end(hass: HomeAssistant, socket_enabled, hass_client) -> None:
    target = URL(E2E_URL)
    proxy = Proxy(target.host, target.port)
    await proxy.start()
    url = f"http://127.0.0.1:{proxy.port}"
    try:
        # Feil nøkkel gir riktig feilmelding i oppsettet.
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"url": url, "api_token": "feil", "verify_ssl": False}
        )
        assert result["errors"] == {"base": "invalid_auth"}
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"url": url, "api_token": E2E_TOKEN, "verify_ssl": False}
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()
        entry = result["result"]
        assert entry.state is ConfigEntryState.LOADED
        coordinator = entry.runtime_data
        assert hass.states.get(CONNECTION).state == STATE_ON
        start_items = int(hass.states.get(TODO).state)

        # Bryter og klokkeslett endrer tidsplanen på serveren.
        await hass.services.async_call("switch", "turn_off", {"entity_id": SWITCH}, blocking=True)
        assert (await coordinator.client._json("GET", "/api/schedule"))["enabled"] is False
        await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
        assert hass.states.get(SWITCH).state == STATE_ON
        old_time = hass.states.get(TIME).state
        await hass.services.async_call("time", "set_value", {"entity_id": TIME, "time": "07:15:00"}, blocking=True)
        assert (await coordinator.client._json("GET", "/api/schedule"))["time"] == "07:15"
        await hass.services.async_call("time", "set_value", {"entity_id": TIME, "time": old_time}, blocking=True)

        # Handlelisten.
        await hass.services.async_call("todo", "add_item", {"entity_id": TODO, "item": "E2E-melk"}, blocking=True)
        assert int(hass.states.get(TODO).state) == start_items + 1
        await hass.services.async_call("todo", "remove_item", {"entity_id": TODO, "item": ["E2E-melk"]}, blocking=True)
        assert int(hass.states.get(TODO).state) == start_items

        # Lapp og bong (filutskrift), og bildet av siste bong via API-nøkkelen.
        response = await hass.services.async_call(
            DOMAIN, "print_note", {"text": "Hei fra Home Assistant", "size": "stor"}, blocking=True, return_response=True
        )
        assert response["message"]
        await _press(hass, PRINT)
        await coordinator.async_refresh()
        assert hass.states.get("binary_sensor.bongskriver_print_problem").state == STATE_OFF
        client = await hass_client()
        resp = await client.get(f"/api/image_proxy/{IMAGE}")
        assert resp.status == HTTPStatus.OK
        assert (await resp.read()).startswith(b"\x89PNG")

        # Kabelen klippes: tilkoblingen avvises.
        await proxy.set_mode("refuse")
        await coordinator.async_refresh()
        assert hass.states.get(SWITCH).state == STATE_UNAVAILABLE
        assert hass.states.get(CONNECTION).state == STATE_OFF
        # Utilgjengelige knapper hopper HA selv over. Handlingene gir en ryddig feilmelding.
        await _press(hass, PRINT)
        with pytest.raises(HomeAssistantError) as err:
            await hass.services.async_call(DOMAIN, "print_note", {"text": "Hei"}, blocking=True)
        assert err.value.translation_key == "cannot_connect"

        # Serveren godtar tilkoblingen, men svarer aldri. Hentingen gis opp etter tidsavbruddet.
        await proxy.set_mode("blackhole")
        coordinator.client.request_timeout = 1.0
        started = time.monotonic()
        await coordinator.async_refresh()
        assert time.monotonic() - started < 3
        assert hass.states.get(SWITCH).state == STATE_UNAVAILABLE
        assert hass.state is CoreState.running

        # Tilbake: alt virker igjen uten omstart.
        await proxy.set_mode("up")
        await coordinator.async_refresh()
        assert hass.states.get(SWITCH).state == STATE_ON
        assert hass.states.get(CONNECTION).state == STATE_ON

        assert await hass.config_entries.async_unload(entry.entry_id)
    finally:
        await proxy.stop()

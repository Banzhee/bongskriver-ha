"""Bongskriver: styr morgenbongen fra Home Assistant.

Failsafe: oppsettet lykkes selv om serveren er nede. Da er entitetene «utilgjengelig» og
«Tilkobling» er av, til serveren svarer igjen (sjekkes hvert 30. sekund). Ingen forespørsel
kan henge lenger enn tidsavbruddet i api.py, og ingen feil fra nettverket når Home Assistant
som noe annet enn en logglinje eller en feilmelding på handlingen som ble kjørt.
"""

from __future__ import annotations

from homeassistant.const import CONF_API_TOKEN, CONF_URL, CONF_VERIFY_SSL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import BongskriverClient
from .const import DOMAIN
from .coordinator import BongskriverConfigEntry, BongskriverCoordinator
from .services import async_setup_services

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.IMAGE,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
    Platform.TODO,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: BongskriverConfigEntry) -> bool:
    session = async_get_clientsession(hass, verify_ssl=entry.data.get(CONF_VERIFY_SSL, False))
    client = BongskriverClient(session, entry.data[CONF_URL], entry.data.get(CONF_API_TOKEN))
    coordinator = BongskriverCoordinator(hass, entry, client)

    # Bevisst ikke async_config_entry_first_refresh(): den stopper oppsettet når serveren er
    # nede. async_refresh() kaster aldri. Feiler den, logges det én gang, entitetene blir
    # utilgjengelige og koordinatoren fortsetter å prøve. Avvist nøkkel starter ny innlogging.
    await coordinator.async_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BongskriverConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

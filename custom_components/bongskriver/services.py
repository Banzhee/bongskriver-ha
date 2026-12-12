"""Handlinger (tjenester): skriv ut en lapp og endre tidsplanen."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
import voluptuous as vol

from .const import ATTR_CONFIG_ENTRY_ID, DOMAIN, NOTE_SIZES, NOTE_SYMBOLS, WEEKDAYS
from .coordinator import BongskriverCoordinator

SERVICE_PRINT_NOTE = "print_note"
SERVICE_SET_SCHEDULE = "set_schedule"

PRINT_NOTE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required("text"): vol.All(cv.string, vol.Length(min=1, max=4000)),
        vol.Optional("title"): vol.All(cv.string, vol.Length(max=200)),
        vol.Optional("size"): vol.In(NOTE_SIZES),
        vol.Optional("symbol"): vol.In(NOTE_SYMBOLS),
        vol.Optional("sender"): vol.All(cv.string, vol.Length(max=100)),
    }
)

SET_SCHEDULE_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
            vol.Optional("enabled"): cv.boolean,
            vol.Optional("time"): cv.time,
            vol.Optional("days"): vol.All(cv.ensure_list, [vol.In(WEEKDAYS)]),
        }
    ),
    cv.has_at_least_one_key("enabled", "time", "days"),
)


def _coordinator(hass: HomeAssistant, call: ServiceCall) -> BongskriverCoordinator:
    """Finn Bongskriver-oppføringen. Valgfri når det bare finnes én."""
    entry_id = call.data.get(ATTR_CONFIG_ENTRY_ID)
    if entry_id:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="entry_not_found")
    else:
        entries = hass.config_entries.async_entries(DOMAIN)
        if not entries:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="entry_not_found")
        if len(entries) > 1:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="multiple_entries")
        entry = entries[0]
    if entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="entry_not_loaded")
    return entry.runtime_data


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Registreres én gang i async_setup, så handlingene finnes selv om serveren er nede."""

    async def print_note(call: ServiceCall) -> ServiceResponse:
        message = await _coordinator(hass, call).async_print_note(
            call.data["text"],
            title=call.data.get("title"),
            size=call.data.get("size"),
            symbol=call.data.get("symbol"),
            sender=call.data.get("sender"),
        )
        return {"message": message} if call.return_response else None

    async def set_schedule(call: ServiceCall) -> None:
        days = call.data.get("days")
        at = call.data.get("time")
        await _coordinator(hass, call).async_set_schedule(
            enabled=call.data.get("enabled"),
            time=at.strftime("%H:%M") if at is not None else None,
            days=[WEEKDAYS.index(day) for day in days] if days is not None else None,
        )

    hass.services.async_register(
        DOMAIN, SERVICE_PRINT_NOTE, print_note, schema=PRINT_NOTE_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )
    hass.services.async_register(DOMAIN, SERVICE_SET_SCHEDULE, set_schedule, schema=SET_SCHEDULE_SCHEMA)

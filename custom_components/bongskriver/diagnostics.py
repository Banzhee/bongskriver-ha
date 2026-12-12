"""Diagnostikk (Enheter → Bongskriver → Last ned diagnostikk). API-nøkkelen fjernes."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_TOKEN
from homeassistant.core import HomeAssistant

from .coordinator import BongskriverConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: BongskriverConfigEntry) -> dict[str, Any]:
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), {CONF_API_TOKEN}),
        "last_update_success": coordinator.last_update_success,
        "last_exception": str(coordinator.last_exception) if coordinator.last_exception else None,
        "data": asdict(coordinator.data) if coordinator.data else None,
    }

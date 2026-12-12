"""Bryter for automatisk utskrift (morgenbongen)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import BongskriverConfigEntry
from .entity import BongskriverEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: BongskriverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([ScheduleSwitch(entry.runtime_data, "schedule")])


class ScheduleSwitch(BongskriverEntity, SwitchEntity):
    """På: bongen skrives ut automatisk på valgt klokkeslett og ukedager."""

    @property
    def is_on(self) -> bool | None:
        enabled = self._data.schedule.get("enabled")
        return enabled if isinstance(enabled, bool) else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_schedule(enabled=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_schedule(enabled=False)

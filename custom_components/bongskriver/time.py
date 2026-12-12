"""Klokkeslett for morgenbongen."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import BongskriverConfigEntry
from .entity import BongskriverEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: BongskriverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([PrintTime(entry.runtime_data, "print_time")])


class PrintTime(BongskriverEntity, TimeEntity):
    """Når bongen skrives ut (f.eks. 06:30)."""

    @property
    def native_value(self) -> time | None:
        raw = self._data.schedule.get("time")
        try:
            hour, minute = str(raw).split(":")
            return time(int(hour), int(minute))
        except (TypeError, ValueError):
            return None

    async def async_set_value(self, value: time) -> None:
        await self.coordinator.async_set_schedule(time=value.strftime("%H:%M"))

"""Binære sensorer: tilkobling til serveren og om siste utskrift feilet."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import BongskriverConfigEntry
from .entity import BongskriverEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: BongskriverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([ConnectionSensor(coordinator, "connection"), PrintProblemSensor(coordinator, "print_problem")])


class ConnectionSensor(BongskriverEntity, BinarySensorEntity):
    """Om Bongskriver svarer. Er alltid tilgjengelig, så den kan brukes til varsler når serveren er nede."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return self.coordinator.last_update_success and self.coordinator.data is not None


class PrintProblemSensor(BongskriverEntity, BinarySensorEntity):
    """På når siste utskrift av bongen feilet (f.eks. skriveren var av eller tom for papir)."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def _result(self) -> dict[str, Any]:
        result = self._data.status.get("last_result")
        return result if isinstance(result, dict) else {}

    @property
    def is_on(self) -> bool | None:
        ok = self._result.get("ok")
        return (not ok) if isinstance(ok, bool) else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"message": self._result.get("message")}

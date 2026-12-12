"""Sensorer: neste og siste utskrift."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import BongskriverConfigEntry
from .entity import BongskriverEntity, parse_timestamp

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: BongskriverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([NextPrintSensor(coordinator, "next_print"), LastPrintSensor(coordinator, "last_print")])


class NextPrintSensor(BongskriverEntity, SensorEntity):
    """Neste planlagte utskrift. Ukjent når automatisk utskrift er av."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self) -> datetime | None:
        return parse_timestamp(self._data.schedule.get("next_run"))


class LastPrintSensor(BongskriverEntity, SensorEntity):
    """Siste utskrift av bongen (planlagt eller manuell), med resultatet som attributter."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def _result(self) -> dict[str, Any]:
        result = self._data.status.get("last_result")
        return result if isinstance(result, dict) else {}

    @property
    def native_value(self) -> datetime | None:
        return parse_timestamp(self._result.get("time"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        result = self._result
        return {"ok": result.get("ok"), "message": result.get("message"), "source": result.get("source")}

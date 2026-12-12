"""Felles grunnlag for entitetene."""

from __future__ import annotations

from datetime import datetime

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .api import BongskriverData
from .const import DEFAULT_NAME, DOMAIN
from .coordinator import BongskriverCoordinator

_EMPTY = BongskriverData()


class BongskriverEntity(CoordinatorEntity[BongskriverCoordinator]):
    """Alle entitetene hører til én enhet per Bongskriver-server."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: BongskriverCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=DEFAULT_NAME,
            manufacturer="Bongskriver",
            model="Morgenbong for Star TSP100",
            sw_version=coordinator.data.version if coordinator.data else None,
            configuration_url=coordinator.client.url,
        )

    @property
    def _data(self) -> BongskriverData:
        """Siste data, eller tomme data hvis serveren ikke har svart ennå. Aldri None."""
        return self.coordinator.data or _EMPTY


def parse_timestamp(value: object) -> datetime | None:
    """ISO-tidspunkt fra API-et → datetime med tidssone. None hvis det mangler eller er ugyldig."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = dt_util.parse_datetime(value)
    except ValueError:
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.get_default_time_zone())
    return parsed

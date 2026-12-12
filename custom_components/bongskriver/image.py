"""Bilde av den sist utskrevne bongen."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import BongskriverError
from .const import LOGGER
from .coordinator import BongskriverConfigEntry, BongskriverCoordinator
from .entity import BongskriverEntity, parse_timestamp

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: BongskriverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([LastReceiptImage(entry.runtime_data)])


class LastReceiptImage(BongskriverEntity, ImageEntity):
    _attr_content_type = "image/png"

    def __init__(self, coordinator: BongskriverCoordinator) -> None:
        BongskriverEntity.__init__(self, coordinator, "last_receipt")
        ImageEntity.__init__(self, coordinator.hass)
        self._image: bytes | None = None
        self._image_time: datetime | None = None
        self._fetched = False

    @property
    def image_last_updated(self) -> datetime | None:
        status = self._data.status
        if not status.get("has_last_png"):
            return None
        result = status.get("last_result")
        return parse_timestamp(result.get("time")) if isinstance(result, dict) else None

    async def async_image(self) -> bytes | None:
        updated = self.image_last_updated
        if self._fetched and updated == self._image_time:
            return self._image
        try:
            image = await self.coordinator.client.last_receipt()
        except BongskriverError as err:
            # Vis forrige bilde i stedet for en feil.
            LOGGER.debug("Fikk ikke hentet siste bong: %s", err)
            return self._image
        self._image, self._image_time, self._fetched = image, updated, True
        return image

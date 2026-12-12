"""Knapper: skriv ut bongen eller handlelisten nå."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import LOGGER
from .coordinator import BongskriverConfigEntry, BongskriverCoordinator
from .entity import BongskriverEntity

# Én utskrift om gangen fra Home Assistant (serveren har også sin egen lås).
PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class BongskriverButtonDescription(ButtonEntityDescription):
    press_fn: Callable[[BongskriverCoordinator], Awaitable[Any]]


BUTTONS = (
    BongskriverButtonDescription(key="print_receipt", press_fn=lambda c: c.async_print_receipt()),
    BongskriverButtonDescription(key="print_shopping_list", press_fn=lambda c: c.async_print_shopping_list()),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: BongskriverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities(BongskriverButton(entry.runtime_data, desc) for desc in BUTTONS)


class BongskriverButton(BongskriverEntity, ButtonEntity):
    entity_description: BongskriverButtonDescription

    def __init__(self, coordinator: BongskriverCoordinator, description: BongskriverButtonDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    async def async_press(self) -> None:
        message = await self.entity_description.press_fn(self.coordinator)
        LOGGER.debug("%s: %s", self.entity_id, message)

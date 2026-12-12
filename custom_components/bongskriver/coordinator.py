"""Henter status fra Bongskriver og kjører kommandoer, uten å slippe feil løs i Home Assistant."""

from __future__ import annotations

from collections.abc import Awaitable
from dataclasses import replace
from typing import Any, TypeVar

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    BongskriverAuthError,
    BongskriverClient,
    BongskriverConnectionError,
    BongskriverData,
    BongskriverError,
)
from .const import DOMAIN, LOGGER, SCAN_INTERVAL

_T = TypeVar("_T")

type BongskriverConfigEntry = ConfigEntry[BongskriverCoordinator]


class BongskriverCoordinator(DataUpdateCoordinator[BongskriverData]):
    """Spør Bongskriver hvert 30. sekund.

    Svarer ikke serveren, blir entitetene «utilgjengelig», og koordinatoren prøver igjen ved
    neste intervall. Home Assistant logger feilen én gang og «recovered» når den er tilbake.
    """

    config_entry: BongskriverConfigEntry

    def __init__(self, hass: HomeAssistant, entry: BongskriverConfigEntry, client: BongskriverClient) -> None:
        super().__init__(hass, LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL)
        self.client = client

    async def _async_update_data(self) -> BongskriverData:
        try:
            return await self.client.fetch_all()
        except BongskriverAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except BongskriverError as err:
            raise UpdateFailed(str(err)) from err

    # ------------------------------------------------------------------ kommandoer

    async def _command(self, call: Awaitable[_T]) -> _T:
        """Kjører en kommando. Feil blir HomeAssistantError, som vises som en melding i
        grensesnittet og stopper bare den ene automasjonen, aldri Home Assistant."""
        try:
            return await call
        except BongskriverAuthError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="invalid_auth") from err
        except BongskriverConnectionError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        except BongskriverError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err

    async def _async_apply(self, **changes: Any) -> None:
        """Bruk svaret fra en kommando med en gang, så brytere o.l. ikke hopper tilbake."""
        if self.data is None:
            await self.async_request_refresh()
            return
        self.async_set_updated_data(replace(self.data, **changes))

    async def async_set_schedule(
        self, *, enabled: bool | None = None, time: str | None = None, days: list[int] | None = None
    ) -> None:
        schedule = await self._command(self.client.set_schedule(enabled=enabled, time=time, days=days))
        await self._async_apply(schedule=schedule)

    async def async_print_receipt(self) -> str:
        message = await self._command(self.client.print_receipt())
        await self.async_request_refresh()
        return message

    async def async_print_shopping_list(self, clear: bool = True) -> str:
        message, items = await self._command(self.client.print_shopping_list(clear))
        await self._async_apply(shopping=items)
        return message

    async def async_add_shopping_items(self, items: list[str]) -> None:
        shopping = await self._command(self.client.add_shopping_items(items))
        await self._async_apply(shopping=shopping)

    async def async_remove_shopping_items(self, item_ids: list[str]) -> None:
        shopping = None
        for item_id in item_ids:
            shopping = await self._command(self.client.remove_shopping_item(item_id))
        if shopping is not None:
            await self._async_apply(shopping=shopping)

    async def async_print_note(self, text: str, **kwargs: Any) -> str:
        return await self._command(self.client.print_note(text, **kwargs))

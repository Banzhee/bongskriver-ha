"""Bongskrivers felles handleliste som gjøremålsliste i Home Assistant."""

from __future__ import annotations

from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntity, TodoListEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import BongskriverConfigEntry
from .entity import BongskriverEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: BongskriverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([ShoppingList(entry.runtime_data, "shopping_list")])


class ShoppingList(BongskriverEntity, TodoListEntity):
    """Bongskriver har ikke «huket av»: en vare som hukes av, fjernes fra listen."""

    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
        | TodoListEntityFeature.UPDATE_TODO_ITEM
    )

    @property
    def todo_items(self) -> list[TodoItem]:
        return [
            TodoItem(
                summary=item["text"],
                uid=item["id"],
                status=TodoItemStatus.NEEDS_ACTION,
                description=f"Fra {item['by']}" if item.get("by") else None,
            )
            for item in self._data.shopping
        ]

    async def async_create_todo_item(self, item: TodoItem) -> None:
        if item.summary:
            await self.coordinator.async_add_shopping_items([item.summary])

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        await self.coordinator.async_remove_shopping_items(uids)

    async def async_update_todo_item(self, item: TodoItem) -> None:
        if not item.uid:
            return
        if item.status == TodoItemStatus.COMPLETED:
            await self.coordinator.async_remove_shopping_items([item.uid])
            return
        current = next((i for i in self._data.shopping if i["id"] == item.uid), None)
        if current and item.summary and item.summary != current["text"]:
            # Ingen «endre» i API-et: fjern den gamle og legg til den nye teksten.
            await self.coordinator.async_remove_shopping_items([item.uid])
            await self.coordinator.async_add_shopping_items([item.summary])

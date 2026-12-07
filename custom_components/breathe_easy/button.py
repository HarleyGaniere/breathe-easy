"""Buttons: It's stuffy, Too loud, and Reset learning."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import BreatheEasyConfigEntry
from .entity import BreatheEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BreatheEasyConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            FeedbackButton(coordinator, "stuffy", stuffy=True),
            FeedbackButton(coordinator, "too_loud", stuffy=False),
            ResetLearningButton(coordinator, "reset_learning"),
        ]
    )


class FeedbackButton(BreatheEntity, ButtonEntity):
    """It's stuffy (or Too loud): change now, and learn it for this time of day."""

    def __init__(self, coordinator, key: str, *, stuffy: bool) -> None:
        super().__init__(coordinator, key)
        self._stuffy = stuffy

    async def async_press(self) -> None:
        await self.coordinator.async_feedback(self._stuffy)


class ResetLearningButton(BreatheEntity, ButtonEntity):
    """Forget what the buttons have taught it."""

    _attr_entity_category = EntityCategory.CONFIG

    async def async_press(self) -> None:
        await self.coordinator.async_reset_learning()

"""Shared entity base for Breathe Easy."""

from __future__ import annotations

from homeassistant.helpers.device import async_device_info_to_link_from_entity
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_LINK_DEVICE, DOMAIN, option
from .coordinator import BreatheCoordinator


def own_device_info(coordinator: BreatheCoordinator) -> DeviceInfo:
    entry = coordinator.config_entry
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer="Breathe Easy",
        entry_type=DeviceEntryType.SERVICE,
    )


class BreatheEntity(CoordinatorEntity[BreatheCoordinator]):
    """Base class: on Breathe Easy's own device, or on the purifier's when linked."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: BreatheCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        linked = None
        if option(entry.options, CONF_LINK_DEVICE):
            linked = async_device_info_to_link_from_entity(coordinator.hass, coordinator.fan_id)
        self._attr_device_info = linked or own_device_info(coordinator)

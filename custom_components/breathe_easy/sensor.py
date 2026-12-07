"""Sensors: what it's doing and why, and the room's air quality."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import BreatheEasyConfigEntry, engine
from .entity import BreatheEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BreatheEasyConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([StatusSensor(coordinator, "status"), AirSensor(coordinator, "air_quality")])


class StatusSensor(BreatheEntity, SensorEntity):
    """What the purifier is set to do, and why."""

    @property
    def native_value(self) -> str | None:
        return self.coordinator.data.status[:255] if self.coordinator.data else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c = self.coordinator
        decision = c.data.decision if c.data else None
        return {
            "mode": decision.mode if decision else None,
            "speed": decision.speed if decision else None,
            "boost": c.boost,
            "boost_until": dt_util.as_local(c.boost_until).isoformat() if c.boost_until else None,
            "paused_until": (
                dt_util.as_local(c.paused_until).isoformat() if c.paused_until else None
            ),
            "learned": dict(zip(engine.BLOCKS, c.learned, strict=True)),
            "outdoor_air_quality": (
                engine.LEVEL_NAMES[c.data.outdoor] if c.data and c.data.outdoor else None
            ),
        }


class AirSensor(BreatheEntity, SensorEntity):
    """The worst air quality level among the room's sensors."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(engine.LEVEL_NAMES.values())

    @property
    def native_value(self) -> str | None:
        data = self.coordinator.data
        if data is None or data.level is None:
            return None
        return engine.LEVEL_NAMES[data.level]

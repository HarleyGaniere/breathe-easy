"""Names, defaults and option helpers for Breathe Easy."""

from __future__ import annotations

from typing import Any

from homeassistant.const import Platform

from . import engine

DOMAIN = "breathe_easy"
PLATFORMS = [Platform.BUTTON, Platform.SENSOR, Platform.SWITCH]

CONF_FAN = "fan"
CONF_SENSORS = "sensors"
CONF_SENSOR_KIND = "sensor_kind"
CONF_BASE_SPEED = "base_speed"
CONF_MAX_SPEED = "max_speed"
CONF_EASE_DOWN = "ease_down_minutes"
CONF_BED_ENABLED = "bed_enabled"
CONF_BED_START = "bed_start"
CONF_BED_END = "bed_end"
CONF_BED_MODE = "bed_mode"
CONF_BED_MAX_SPEED = "bed_max_speed"
CONF_QUIET_ENTITY = "quiet_entity"
CONF_QUIET_ACTION = "quiet_action"
CONF_PEOPLE = "people"
CONF_AWAY_SPEED = "away_speed"
CONF_PAUSE = "pause_minutes"
CONF_BOOST = "boost_minutes"
CONF_PLASMAWAVE_OFF = "plasmawave_off"
CONF_LINK_DEVICE = "link_device"
CONF_CLEANING = "cleaning_times"
CONF_OUTDOOR_SENSORS = "outdoor_sensors"
CONF_OUTDOOR_WEIGHT = "outdoor_weight"

DEFAULTS: dict[str, Any] = {
    CONF_SENSORS: [],
    CONF_SENSOR_KIND: engine.KIND_AUTO,
    CONF_BASE_SPEED: 1,
    CONF_MAX_SPEED: 4,
    CONF_EASE_DOWN: 10,
    CONF_BED_ENABLED: False,
    CONF_BED_START: "22:00:00",
    CONF_BED_END: "07:00:00",
    CONF_BED_MODE: engine.BED_SLEEP,
    CONF_BED_MAX_SPEED: 2,
    CONF_QUIET_ACTION: engine.QUIET_SLEEP,
    CONF_PEOPLE: [],
    CONF_AWAY_SPEED: 1,
    CONF_PAUSE: 60,
    CONF_BOOST: 30,
    CONF_PLASMAWAVE_OFF: False,
    CONF_LINK_DEVICE: False,
    CONF_CLEANING: "",
    CONF_OUTDOOR_SENSORS: [],
    CONF_OUTDOOR_WEIGHT: 75,
}

# Winix's integration turns PlasmaWave off with this action
PLASMAWAVE_DOMAIN = "winix"
PLASMAWAVE_OFF_SERVICE = "plasmawave_off"


def option(options: dict[str, Any], key: str) -> Any:
    return options.get(key, DEFAULTS.get(key))


def settings_from_options(options: dict[str, Any]) -> engine.Settings:
    def clock(key: str):
        try:
            return engine.parse_clock(option(options, key))
        except ValueError:
            return engine.parse_clock(DEFAULTS[key])

    try:
        cleaning = engine.parse_windows(option(options, CONF_CLEANING))
    except ValueError:
        cleaning = ()  # the settings screen doesn't save bad lines; be safe anyway

    return engine.Settings(
        base_speed=int(option(options, CONF_BASE_SPEED)),
        max_speed=int(option(options, CONF_MAX_SPEED)),
        bed_enabled=bool(option(options, CONF_BED_ENABLED)),
        bed_start=clock(CONF_BED_START),
        bed_end=clock(CONF_BED_END),
        bed_mode=option(options, CONF_BED_MODE),
        bed_max_speed=int(option(options, CONF_BED_MAX_SPEED)),
        quiet_action=option(options, CONF_QUIET_ACTION),
        away_speed=int(option(options, CONF_AWAY_SPEED)),
        cleaning=cleaning,
        outdoor_weight=int(option(options, CONF_OUTDOOR_WEIGHT)),
    )

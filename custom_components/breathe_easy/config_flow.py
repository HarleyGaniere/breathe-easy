"""Config flow and settings for Breathe Easy."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TimeSelector,
)

from . import engine
from .const import (
    CONF_AWAY_SPEED,
    CONF_BASE_SPEED,
    CONF_BED_ENABLED,
    CONF_BED_END,
    CONF_BED_MAX_SPEED,
    CONF_BED_MODE,
    CONF_BED_START,
    CONF_BOOST,
    CONF_CLEANING,
    CONF_EASE_DOWN,
    CONF_FAN,
    CONF_LINK_DEVICE,
    CONF_MAX_SPEED,
    CONF_OUTDOOR_SENSORS,
    CONF_OUTDOOR_WEIGHT,
    CONF_PAUSE,
    CONF_PEOPLE,
    CONF_PLASMAWAVE_OFF,
    CONF_QUIET_ACTION,
    CONF_QUIET_ENTITY,
    CONF_SENSOR_KIND,
    CONF_SENSORS,
    DEFAULTS,
    DOMAIN,
    option,
)

SPEED = NumberSelector(NumberSelectorConfig(min=1, max=10, step=1, mode=NumberSelectorMode.BOX))


def _minutes(high: int) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=0, max=high, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="min"
        )
    )


def _choice(options: list[str], key: str) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(options=options, translation_key=key, mode=SelectSelectorMode.LIST)
    )


SENSORS = EntitySelector(EntitySelectorConfig(domain="sensor", multiple=True))

# Settings screen: section name -> its fields
SECTIONS: dict[str, dict[str, Any]] = {
    "air": {
        CONF_SENSORS: SENSORS,
        CONF_SENSOR_KIND: _choice(engine.KINDS, CONF_SENSOR_KIND),
        CONF_BASE_SPEED: SPEED,
        CONF_MAX_SPEED: SPEED,
        CONF_EASE_DOWN: _minutes(120),
    },
    "outdoor": {
        CONF_OUTDOOR_SENSORS: SENSORS,
        CONF_OUTDOOR_WEIGHT: NumberSelector(
            NumberSelectorConfig(
                min=0, max=100, step=25, mode=NumberSelectorMode.SLIDER, unit_of_measurement="%"
            )
        ),
    },
    "cleaning": {
        CONF_CLEANING: TextSelector(TextSelectorConfig(multiline=True)),
    },
    "bedtime": {
        CONF_BED_ENABLED: BooleanSelector(),
        CONF_BED_START: TimeSelector(),
        CONF_BED_END: TimeSelector(),
        CONF_BED_MODE: _choice(engine.BED_MODES, CONF_BED_MODE),
        CONF_BED_MAX_SPEED: SPEED,
    },
    "quiet": {
        CONF_QUIET_ENTITY: EntitySelector(
            EntitySelectorConfig(domain=["input_boolean", "switch", "binary_sensor"])
        ),
        CONF_QUIET_ACTION: _choice(engine.QUIET_ACTIONS, CONF_QUIET_ACTION),
    },
    "away": {
        CONF_PEOPLE: EntitySelector(
            EntitySelectorConfig(domain=["person", "device_tracker"], multiple=True)
        ),
        CONF_AWAY_SPEED: SPEED,
    },
    "more": {
        CONF_BOOST: _minutes(240),
        CONF_PAUSE: _minutes(720),
        CONF_PLASMAWAVE_OFF: BooleanSelector(),
        CONF_LINK_DEVICE: BooleanSelector(),
    },
}

# Fields that may be left empty
OPTIONAL = {CONF_QUIET_ENTITY, CONF_CLEANING}
NUMBERS = {
    CONF_BASE_SPEED,
    CONF_MAX_SPEED,
    CONF_EASE_DOWN,
    CONF_BED_MAX_SPEED,
    CONF_AWAY_SPEED,
    CONF_BOOST,
    CONF_PAUSE,
    CONF_OUTDOOR_WEIGHT,
}


def default_options(sensors: list[str] | None = None) -> dict[str, Any]:
    options = dict(DEFAULTS)
    options[CONF_SENSORS] = list(sensors or [])
    return options


class BreatheEasyConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a purifier."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_FAN])
            self._abort_if_unique_id_configured()
            state = self.hass.states.get(user_input[CONF_FAN])
            name = user_input.get("name") or (
                state.attributes.get("friendly_name") if state else None
            )
            return self.async_create_entry(
                title=name or user_input[CONF_FAN],
                data={CONF_FAN: user_input[CONF_FAN]},
                options=default_options(user_input.get(CONF_SENSORS)),
            )
        schema = vol.Schema(
            {
                vol.Optional("name"): TextSelector(),
                vol.Required(CONF_FAN): EntitySelector(EntitySelectorConfig(domain="fan")),
                vol.Optional(CONF_SENSORS, default=[]): SENSORS,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return BreatheEasyOptionsFlow()


class BreatheEasyOptionsFlow(OptionsFlow):
    """All of a purifier's settings on one screen, in sections."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        options = dict(self.config_entry.options)
        errors: dict[str, str] = {}
        placeholders = {"problem": ""}
        if user_input is not None:
            for name, fields in SECTIONS.items():
                given = user_input.get(name, {})
                for key in fields:
                    if key in given:
                        value = given[key]
                        options[key] = int(value) if key in NUMBERS else value
                    elif key in OPTIONAL:
                        options.pop(key, None)
            try:
                engine.parse_windows(options.get(CONF_CLEANING, ""))
            except ValueError as err:
                errors["base"] = "bad_cleaning"
                placeholders["problem"] = str(err)
            else:
                return self.async_create_entry(data=options)

        schema: dict[Any, Any] = {}
        for name, fields in SECTIONS.items():
            inner: dict[Any, Any] = {}
            for key, selector in fields.items():
                if key in OPTIONAL:
                    current = options.get(key)
                    marker = vol.Optional(
                        key, description={"suggested_value": current} if current else None
                    )
                else:
                    marker = vol.Required(key, default=option(options, key))
                inner[marker] = selector
            collapsed = name != "air" and not (errors and name == "cleaning")
            schema[vol.Required(name)] = section(vol.Schema(inner), {"collapsed": collapsed})
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders=placeholders,
        )

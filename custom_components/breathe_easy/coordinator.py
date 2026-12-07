"""Coordinator: reads the air, decides, and drives the purifier."""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_HOME, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Context, Event, HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import engine
from .const import (
    CONF_BOOST,
    CONF_EASE_DOWN,
    CONF_FAN,
    CONF_OUTDOOR_SENSORS,
    CONF_PAUSE,
    CONF_PEOPLE,
    CONF_PLASMAWAVE_OFF,
    CONF_QUIET_ENTITY,
    CONF_SENSOR_KIND,
    CONF_SENSORS,
    DOMAIN,
    PLASMAWAVE_DOMAIN,
    PLASMAWAVE_OFF_SERVICE,
    option,
    settings_from_options,
)

_LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL = timedelta(minutes=1)
# A change to the purifier this soon after one of ours is taken as the cloud
# catching up, not a person changing it.
SETTLE_TIME = timedelta(seconds=90)
BOOST_LIMIT = 2  # the buttons can push at most this many speeds either way

STATUS_UNAVAILABLE = "Purifier unavailable"
STATUS_DISABLED = "Automatic control is off"


@dataclass
class BreatheData:
    """One evaluation."""

    status: str
    level: int | None
    outdoor: int | None
    decision: engine.Decision | None
    updated: datetime


def _usable(state: State | None) -> bool:
    return state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)


class BreatheCoordinator(DataUpdateCoordinator[BreatheData]):
    """Looks after one purifier."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=UPDATE_INTERVAL,
        )
        self.fan_id: str = entry.data[CONF_FAN]
        self.settings = settings_from_options(entry.options)
        self.enabled = True
        self.learned = [0.0] * len(engine.BLOCKS)
        self.boost = 0
        self.boost_until: datetime | None = None
        self.paused_until: datetime | None = None
        self._applied: engine.Decision | None = None
        self._applied_at: datetime | None = None
        self._lower_since: datetime | None = None
        self._contexts: deque[str] = deque(maxlen=20)
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")

    # Saved state

    async def async_load_state(self) -> None:
        saved = await self._store.async_load() or {}
        self.enabled = bool(saved.get("enabled", True))
        learned = saved.get("learned")
        if isinstance(learned, list) and len(learned) == len(engine.BLOCKS):
            self.learned = [float(v) for v in learned]

    def _state_to_save(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "learned": self.learned}

    def _save(self) -> None:
        self._store.async_delay_save(self._state_to_save, 5)

    # Listening

    def start_listening(self) -> None:
        options = self.config_entry.options
        watched = (
            list(option(options, CONF_SENSORS))
            + list(option(options, CONF_OUTDOOR_SENSORS))
            + list(option(options, CONF_PEOPLE))
        )
        if quiet := options.get(CONF_QUIET_ENTITY):
            watched.append(quiet)

        async def _changed(_event: Event) -> None:
            await self.async_request_refresh()

        if watched:
            self.config_entry.async_on_unload(
                async_track_state_change_event(self.hass, watched, _changed)
            )
        self.config_entry.async_on_unload(
            async_track_state_change_event(self.hass, [self.fan_id], self._fan_changed)
        )

    async def _fan_changed(self, event: Event) -> None:
        """Pause when someone changes the purifier by hand."""
        new: State | None = event.data.get("new_state")
        if not self.enabled or self._applied is None or not _usable(new):
            return
        if event.context.id in self._contexts:
            return
        now = dt_util.utcnow()
        if self._applied_at and now - self._applied_at < SETTLE_TIME:
            return
        if self._matches(new, self._applied):
            return
        minutes = int(option(self.config_entry.options, CONF_PAUSE))
        if minutes <= 0:
            return
        self.paused_until = now + timedelta(minutes=minutes)
        _LOGGER.debug("%s was changed by hand; pausing for %s minutes", self.fan_id, minutes)
        await self.async_request_refresh()

    # Controls

    async def async_set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self.paused_until = None
        self._applied = None
        self._save()
        await self.async_refresh()

    async def async_feedback(self, stuffy: bool) -> None:
        """It's stuffy (or Too loud): change now, and learn it for this time of day."""
        now = dt_util.utcnow()
        block = engine.block_of(dt_util.as_local(now))
        self.learned = engine.learn(self.learned, block, stuffy)
        if self.boost_until is None or now >= self.boost_until:
            self.boost = 0
        step = 1 if stuffy else -1
        self.boost = int(engine.clamp(self.boost + step, -BOOST_LIMIT, BOOST_LIMIT))
        self.boost_until = now + timedelta(
            minutes=int(option(self.config_entry.options, CONF_BOOST))
        )
        self.paused_until = None  # pressing a button means "do this now"
        self._save()
        await self.async_refresh()

    async def async_reset_learning(self) -> None:
        self.learned = [0.0] * len(engine.BLOCKS)
        self.boost = 0
        self.boost_until = None
        self._save()
        await self.async_refresh()

    # Reading

    def _fan(self) -> State | None:
        return self.hass.states.get(self.fan_id)

    @staticmethod
    def _sleep_preset(fan: State) -> str | None:
        for preset in fan.attributes.get("preset_modes") or []:
            if "sleep" in str(preset).lower():
                return preset
        return None

    @staticmethod
    def _step(fan: State) -> float:
        step = fan.attributes.get("percentage_step")
        try:
            step = float(step)
        except (TypeError, ValueError):
            return 25.0
        return step if 0 < step <= 100 else 25.0

    def _air_level(self, key: str = CONF_SENSORS, kind: str | None = None) -> int | None:
        if kind is None:
            kind = option(self.config_entry.options, CONF_SENSOR_KIND)
        levels = []
        for entity_id in option(self.config_entry.options, key):
            state = self.hass.states.get(entity_id)
            if not _usable(state):
                continue
            levels.append(
                engine.reading_level(
                    state.state,
                    state.attributes.get("unit_of_measurement"),
                    state.attributes.get("device_class"),
                    kind,
                )
            )
        return engine.worst_level(levels)

    def _quiet(self) -> bool:
        entity_id = self.config_entry.options.get(CONF_QUIET_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id else None
        return state is not None and state.state == STATE_ON

    def _away(self) -> bool:
        people = option(self.config_entry.options, CONF_PEOPLE)
        if not people:
            return False
        for entity_id in people:
            state = self.hass.states.get(entity_id)
            if not _usable(state) or state.state == STATE_HOME:
                return False  # unknown counts as home, to be safe
        return True

    # Deciding

    async def _async_update_data(self) -> BreatheData:
        now = dt_util.utcnow()
        local = dt_util.as_local(now)
        if self.boost_until and now >= self.boost_until:
            self.boost, self.boost_until = 0, None
        if self.paused_until and now >= self.paused_until:
            self.paused_until = None

        level = self._air_level()
        outdoor = self._air_level(CONF_OUTDOOR_SENSORS, engine.KIND_AUTO)
        fan = self._fan()
        if not _usable(fan):
            return BreatheData(STATUS_UNAVAILABLE, level, outdoor, None, now)

        speeds = max(1, round(100 / self._step(fan)))
        decision = engine.decide(
            self.settings,
            engine.Inputs(
                now=local,
                level=level,
                speeds=speeds,
                has_sleep=self._sleep_preset(fan) is not None,
                quiet=self._quiet(),
                away=self._away(),
                learned=self.learned[engine.block_of(local)],
                boost=self.boost,
                outdoor=outdoor,
            ),
        )
        decision = self._ease_down(decision, now)

        if not self.enabled:
            return BreatheData(STATUS_DISABLED, level, outdoor, decision, now)
        if self.paused_until:
            until = dt_util.as_local(self.paused_until).strftime("%H:%M")
            return BreatheData(
                f"Paused for a manual change until {until}", level, outdoor, decision, now
            )

        if not self._matches(fan, decision):
            try:
                await self._apply(fan, decision)
            except HomeAssistantError as err:
                _LOGGER.warning("Couldn't change %s: %s", self.fan_id, err)
                return BreatheData(
                    f"Couldn't change the purifier: {err}", level, outdoor, decision, now
                )
        self._applied = decision
        return BreatheData(decision.reason, level, outdoor, decision, now)

    def _ease_down(self, decision: engine.Decision, now: datetime) -> engine.Decision:
        """Speed up right away, but only slow down once the air has stayed better a while."""
        last = self._applied
        lower = (
            last is not None
            and decision.mode == engine.MODE_SPEED
            and last.mode == engine.MODE_SPEED
            and decision.context == last.context == engine.CONTEXT_AIR
            and self.boost == 0
            and (decision.speed or 0) < (last.speed or 0)
        )
        if not lower:
            self._lower_since = None
            return decision
        wait = timedelta(minutes=int(option(self.config_entry.options, CONF_EASE_DOWN)))
        self._lower_since = self._lower_since or now
        if now - self._lower_since >= wait:
            self._lower_since = None
            return decision
        left = max(1, round((wait - (now - self._lower_since)).total_seconds() / 60))
        return engine.Decision(
            last.mode,
            last.speed,
            last.context,
            f"{decision.reason}; slowing to {decision.speed} in {left} min",
        )

    # Acting

    def _matches(self, fan: State, decision: engine.Decision) -> bool:
        """Is the purifier already doing this?"""
        on = fan.state == STATE_ON
        preset = fan.attributes.get("preset_mode")
        sleep = self._sleep_preset(fan)
        if decision.mode == engine.MODE_OFF:
            return not on
        if not on:
            return False
        if decision.mode == engine.MODE_SLEEP:
            return preset is not None and preset == sleep
        if preset is not None and "manual" not in str(preset).lower():
            return False  # Auto or Sleep: it isn't following our speed
        step = self._step(fan)
        try:
            percentage = float(fan.attributes.get("percentage"))
        except (TypeError, ValueError):
            return False
        return abs(percentage - min(100.0, (decision.speed or 1) * step)) < step / 2

    async def _call(self, domain: str, service: str, data: dict[str, Any]) -> None:
        context = Context()
        self._contexts.append(context.id)
        await self.hass.services.async_call(
            domain, service, {"entity_id": self.fan_id, **data}, blocking=True, context=context
        )

    async def _apply(self, fan: State, decision: engine.Decision) -> None:
        if decision.mode == engine.MODE_OFF:
            await self._call("fan", "turn_off", {})
        elif decision.mode == engine.MODE_SLEEP:
            await self._call("fan", "set_preset_mode", {"preset_mode": self._sleep_preset(fan)})
        else:
            percentage = min(100, round((decision.speed or 1) * self._step(fan)))
            await self._call("fan", "set_percentage", {"percentage": percentage})
        self._applied_at = dt_util.utcnow()
        if (
            decision.mode != engine.MODE_OFF
            and option(self.config_entry.options, CONF_PLASMAWAVE_OFF)
            and self.hass.services.has_service(PLASMAWAVE_DOMAIN, PLASMAWAVE_OFF_SERVICE)
        ):
            await self._call(PLASMAWAVE_DOMAIN, PLASMAWAVE_OFF_SERVICE, {})

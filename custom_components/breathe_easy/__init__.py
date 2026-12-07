"""Breathe Easy: run each air purifier by the air in its room."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device import (
    async_entity_id_to_device_id,
    async_remove_stale_devices_links_keep_current_device,
)
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.start import async_at_started

from . import engine
from .const import (
    CONF_BED_ENABLED,
    CONF_BED_END,
    CONF_BED_START,
    CONF_CLEANING,
    CONF_LINK_DEVICE,
    DOMAIN,
    PLATFORMS,
    option,
)
from .coordinator import BreatheCoordinator

type BreatheEasyConfigEntry = ConfigEntry[BreatheCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: BreatheEasyConfigEntry) -> bool:
    """Set up one purifier."""
    coordinator = BreatheCoordinator(hass, entry)
    await coordinator.async_load_state()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _tidy_devices(hass, entry, coordinator)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    coordinator.start_listening()
    _schedule_changes(hass, entry, coordinator)

    async def _started(_hass: HomeAssistant) -> None:
        await coordinator.async_request_refresh()

    if not hass.is_running:  # booting: look again once everything else has loaded
        entry.async_on_unload(async_at_started(hass, _started))
    return True


@callback
def _tidy_devices(
    hass: HomeAssistant, entry: BreatheEasyConfigEntry, coordinator: BreatheCoordinator
) -> None:
    """Keep the entities on one device only, after Show on the purifier's device changes."""
    device_id = None
    if option(entry.options, CONF_LINK_DEVICE):
        device_id = async_entity_id_to_device_id(hass, coordinator.fan_id)
    if device_id is None:
        own = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, entry.entry_id)})
        device_id = own.id if own else None
    if device_id is not None:
        async_remove_stale_devices_links_keep_current_device(hass, entry.entry_id, device_id)


def _schedule_changes(
    hass: HomeAssistant, entry: BreatheEasyConfigEntry, coordinator: BreatheCoordinator
) -> None:
    """Change right when bedtime and cleaning times start and end, not up to a minute later."""
    times = []
    if option(entry.options, CONF_BED_ENABLED):
        for key in (CONF_BED_START, CONF_BED_END):
            try:
                times.append(engine.parse_clock(option(entry.options, key)))
            except ValueError:
                continue
    try:
        for window in engine.parse_windows(option(entry.options, CONF_CLEANING)):
            times += [window.start, window.end]
    except ValueError:
        pass

    async def _refresh(_now) -> None:
        await coordinator.async_request_refresh()

    for at in set(times):
        entry.async_on_unload(
            async_track_time_change(hass, _refresh, hour=at.hour, minute=at.minute, second=0)
        )


async def async_unload_entry(hass: HomeAssistant, entry: BreatheEasyConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload(hass: HomeAssistant, entry: BreatheEasyConfigEntry) -> None:
    """Reload when the options change so the new settings apply."""
    await hass.config_entries.async_reload(entry.entry_id)

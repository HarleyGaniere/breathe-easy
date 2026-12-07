"""Integration tests using a real Home Assistant core with mocked entities."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.breathe_easy.config_flow import default_options
from custom_components.breathe_easy.const import (
    CONF_CLEANING,
    CONF_FAN,
    CONF_LINK_DEVICE,
    CONF_OUTDOOR_SENSORS,
    CONF_PLASMAWAVE_OFF,
    CONF_QUIET_ENTITY,
    CONF_SENSORS,
    DOMAIN,
)

FAN = "fan.office_purifier"
AIR = "sensor.office_purifier_aqi"
QUIET = "input_boolean.recording"


def set_fan(hass, state="on", percentage=25, preset="Manual", context=None):
    hass.states.async_set(
        FAN,
        state,
        {
            "friendly_name": "Office Purifier",
            "percentage": percentage,
            "percentage_step": 25,
            "preset_mode": preset,
            "preset_modes": ["Auto", "Manual", "Sleep"],
        },
        context=context,
    )


def set_air(hass, value):
    hass.states.async_set(AIR, str(value))


async def setup(hass: HomeAssistant, **options):
    set_fan(hass)
    set_air(hass, 1)
    calls = {
        name: async_mock_service(hass, "fan", name)
        for name in ("set_percentage", "set_preset_mode", "turn_off", "turn_on")
    }
    opts = default_options([AIR])
    opts.update(options)
    entry = MockConfigEntry(
        domain=DOMAIN, title="Office", data={CONF_FAN: FAN}, options=opts, unique_id=FAN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, calls


async def settle(hass, freezer, minutes=2):
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def test_setup_creates_entities(hass: HomeAssistant):
    _, calls = await setup(hass)
    assert hass.states.get("sensor.office_status").state == "Air good"
    assert hass.states.get("sensor.office_air_quality").state == "good"
    assert hass.states.get("switch.office_automatic_control").state == "on"
    assert hass.states.get("button.office_it_s_stuffy") is not None
    assert not calls["set_percentage"]  # already at speed 1


async def test_speeds_up_with_poor_air(hass: HomeAssistant):
    _, calls = await setup(hass)
    set_air(hass, 3)
    await hass.async_block_till_done()
    assert calls["set_percentage"][-1].data == {"entity_id": FAN, "percentage": 75}


async def test_waits_before_slowing_down(hass: HomeAssistant, freezer):
    _, calls = await setup(hass)
    set_air(hass, 3)
    await hass.async_block_till_done()
    set_fan(hass, percentage=75, context=Context(id=calls["set_percentage"][-1].context.id))
    set_air(hass, 1)
    await settle(hass, freezer, minutes=1)
    assert len(calls["set_percentage"]) == 1
    assert "slowing to 1" in hass.states.get("sensor.office_status").state
    await settle(hass, freezer, minutes=11)
    assert calls["set_percentage"][-1].data["percentage"] == 25


async def test_manual_change_pauses(hass: HomeAssistant, freezer):
    _, calls = await setup(hass)
    set_air(hass, 2)
    await hass.async_block_till_done()
    set_fan(hass, percentage=50, context=Context(id=calls["set_percentage"][-1].context.id))
    await settle(hass, freezer)
    set_fan(hass, percentage=100)  # someone pressed the purifier's button
    await hass.async_block_till_done()
    assert "Paused" in hass.states.get("sensor.office_status").state
    set_air(hass, 4)
    await hass.async_block_till_done()
    assert len(calls["set_percentage"]) == 1


async def test_change_soon_after_ours_is_not_manual(hass: HomeAssistant):
    _, calls = await setup(hass)
    set_air(hass, 2)
    await hass.async_block_till_done()
    set_fan(hass, percentage=25)  # the cloud reporting late
    await hass.async_block_till_done()
    assert "Paused" not in hass.states.get("sensor.office_status").state


async def test_stuffy_button(hass: HomeAssistant):
    entry, calls = await setup(hass)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.office_it_s_stuffy"}, blocking=True
    )
    assert calls["set_percentage"][-1].data["percentage"] == 50
    coordinator = entry.runtime_data
    assert max(coordinator.learned) == 0.5


async def test_too_loud_and_reset(hass: HomeAssistant):
    entry, calls = await setup(hass)
    set_air(hass, 3)
    await hass.async_block_till_done()
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.office_too_loud"}, blocking=True
    )
    assert calls["set_percentage"][-1].data["percentage"] == 50
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.office_reset_learning"}, blocking=True
    )
    assert entry.runtime_data.learned == [0.0] * 4


async def test_quiet_time(hass: HomeAssistant):
    hass.states.async_set(QUIET, "off")
    _, calls = await setup(hass, **{CONF_QUIET_ENTITY: QUIET})
    hass.states.async_set(QUIET, "on")
    await hass.async_block_till_done()
    assert calls["set_preset_mode"][-1].data == {"entity_id": FAN, "preset_mode": "Sleep"}


async def test_plasmawave_off(hass: HomeAssistant):
    plasma = async_mock_service(hass, "winix", "plasmawave_off")
    _, calls = await setup(hass, **{CONF_PLASMAWAVE_OFF: True})
    set_air(hass, 2)
    await hass.async_block_till_done()
    assert calls["set_percentage"]
    assert plasma[-1].data == {"entity_id": FAN}


async def test_disabled_leaves_it_alone(hass: HomeAssistant):
    _, calls = await setup(hass)
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.office_automatic_control"}, blocking=True
    )
    set_air(hass, 4)
    await hass.async_block_till_done()
    assert not calls["set_percentage"]
    assert hass.states.get("sensor.office_status").state == "Automatic control is off"


async def test_unavailable_purifier(hass: HomeAssistant):
    _, calls = await setup(hass)
    hass.states.async_set(FAN, "unavailable")
    set_air(hass, 4)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.office_status").state == "Purifier unavailable"
    assert not calls["set_percentage"]


async def test_config_flow(hass: HomeAssistant):
    set_fan(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Office", CONF_FAN: FAN, CONF_SENSORS: [AIR]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Office"
    assert result["options"][CONF_SENSORS] == [AIR]

    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    again = await hass.config_entries.flow.async_configure(again["flow_id"], {CONF_FAN: FAN})
    assert again["type"] is FlowResultType.ABORT


async def test_options_flow(hass: HomeAssistant):
    hass.states.async_set(QUIET, "off")
    entry, _ = await setup(hass, **{CONF_QUIET_ENTITY: QUIET})
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "air": {
                CONF_SENSORS: [AIR],
                "sensor_kind": "auto",
                "base_speed": 2,
                "max_speed": 4,
                "ease_down_minutes": 5,
            },
            "outdoor": {},
            "cleaning": {},
            "bedtime": {
                "bed_enabled": True,
                "bed_start": "21:30:00",
                "bed_end": "06:30:00",
                "bed_mode": "sleep",
                "bed_max_speed": 2,
            },
            "quiet": {"quiet_action": "off"},
            "away": {"people": [], "away_speed": 1},
            "more": {"boost_minutes": 30, "pause_minutes": 60, "plasmawave_off": True},
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["base_speed"] == 2
    assert entry.options["bed_start"] == "21:30:00"
    assert CONF_QUIET_ENTITY not in entry.options
    assert entry.options[CONF_PLASMAWAVE_OFF] is True


def purifier_device(hass: HomeAssistant) -> dr.DeviceEntry:
    """Register the purifier as another integration's device, like Winix does."""
    other = MockConfigEntry(domain="winix")
    other.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=other.entry_id, identifiers={("winix", "5520")}, name="Winix 5520"
    )
    er.async_get(hass).async_get_or_create(
        "fan", "winix", "5520", suggested_object_id="office_purifier", device_id=device.id
    )
    return device


def device_of(hass: HomeAssistant, entity_id: str) -> str | None:
    return er.async_get(hass).async_get(entity_id).device_id


async def test_separate_device_by_default(hass: HomeAssistant):
    purifier = purifier_device(hass)
    entry, _ = await setup(hass)
    own = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, entry.entry_id)})
    assert own is not None
    assert device_of(hass, "sensor.office_status") == own.id
    assert entry.entry_id not in dr.async_get(hass).async_get(purifier.id).config_entries


async def test_show_on_purifier_device(hass: HomeAssistant):
    purifier = purifier_device(hass)
    entry, _ = await setup(hass, **{CONF_LINK_DEVICE: True})
    registry = dr.async_get(hass)
    assert registry.async_get_device(identifiers={(DOMAIN, entry.entry_id)}) is None
    for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        assert entity.device_id == purifier.id


async def test_turning_link_off_moves_them_back(hass: HomeAssistant):
    purifier = purifier_device(hass)
    entry, _ = await setup(hass, **{CONF_LINK_DEVICE: True})
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_LINK_DEVICE: False}
    )
    await hass.async_block_till_done()
    registry = dr.async_get(hass)
    own = registry.async_get_device(identifiers={(DOMAIN, entry.entry_id)})
    assert own is not None
    for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        assert entity.device_id == own.id
    assert entry.entry_id not in registry.async_get(purifier.id).config_entries


async def test_link_without_purifier_device_falls_back(hass: HomeAssistant):
    entry, _ = await setup(hass, **{CONF_LINK_DEVICE: True})
    own = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, entry.entry_id)})
    assert own is not None
    assert device_of(hass, "sensor.office_status") == own.id


OUTDOOR = "sensor.airnow_air_quality_index"


async def test_outdoor_air(hass: HomeAssistant):
    hass.states.async_set(OUTDOOR, "40", {"device_class": "aqi"})
    _, calls = await setup(hass, **{CONF_OUTDOOR_SENSORS: [OUTDOOR]})
    assert not calls["set_percentage"]
    hass.states.async_set(OUTDOOR, "180", {"device_class": "aqi"})  # wildfire smoke
    await hass.async_block_till_done()
    assert calls["set_percentage"][-1].data["percentage"] == 75
    attrs = hass.states.get("sensor.office_status").attributes
    assert attrs["outdoor_air_quality"] == "very_poor"


async def test_options_reject_bad_cleaning_times(hass: HomeAssistant):
    entry, _ = await setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    user_input = {
        "air": {
            CONF_SENSORS: [AIR],
            "sensor_kind": "auto",
            "base_speed": 1,
            "max_speed": 4,
            "ease_down_minutes": 10,
        },
        "outdoor": {CONF_OUTDOOR_SENSORS: [], "outdoor_weight": 75},
        "cleaning": {CONF_CLEANING: "1pm until 2pm fast"},
        "bedtime": {
            "bed_enabled": False,
            "bed_start": "22:00:00",
            "bed_end": "07:00:00",
            "bed_mode": "sleep",
            "bed_max_speed": 2,
        },
        "quiet": {"quiet_action": "sleep"},
        "away": {"people": [], "away_speed": 1},
        "more": {
            "boost_minutes": 30,
            "pause_minutes": 60,
            "plasmawave_off": False,
            "link_device": False,
        },
    }
    result = await hass.config_entries.options.async_configure(result["flow_id"], user_input)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "bad_cleaning"}
    user_input["cleaning"] = {CONF_CLEANING: "13:00-14:00 4"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], user_input)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_CLEANING] == "13:00-14:00 4"

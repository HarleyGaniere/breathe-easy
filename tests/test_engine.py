"""Tests for the decision logic."""

from datetime import datetime, time

import pytest

from custom_components.breathe_easy import engine
from custom_components.breathe_easy.engine import Inputs, Settings

NOON = datetime(2026, 12, 7, 12, 0)
MIDNIGHT = datetime(2026, 12, 7, 0, 30)


@pytest.mark.parametrize(
    ("state", "unit", "device_class", "kind", "level"),
    [
        ("5", "µg/m³", "pm25", "auto", 1),
        ("20", "µg/m³", None, "auto", 2),
        ("40", None, "pm25", "auto", 3),
        ("80", "µg/m³", "pm25", "auto", 4),
        ("1", None, None, "auto", 1),
        ("3", None, None, "auto", 3),
        ("120", None, "aqi", "auto", 3),
        ("42", None, None, "auto", 1),
        ("Good", None, None, "auto", 1),
        ("fair", None, None, "auto", 2),
        ("Very Poor", None, None, "auto", 4),
        ("unhealthy for sensitive groups", None, None, "auto", 3),
        ("3", None, None, "aqi", 1),
        ("30", None, None, "pm25", 2),
        ("7", None, None, "level", 4),
        ("nonsense", None, None, "auto", None),
        ("-1", None, None, "auto", None),
    ],
)
def test_reading_level(state, unit, device_class, kind, level):
    assert engine.reading_level(state, unit, device_class, kind) == level


def test_worst_level():
    assert engine.worst_level([1, None, 3, 2]) == 3
    assert engine.worst_level([None]) is None


def test_speed_follows_air():
    s = Settings()
    assert engine.decide(s, Inputs(NOON, 1)).speed == 1
    assert engine.decide(s, Inputs(NOON, 2)).speed == 2
    assert engine.decide(s, Inputs(NOON, 4)).speed == 4


def test_base_and_max_speed():
    s = Settings(base_speed=2, max_speed=3)
    assert engine.decide(s, Inputs(NOON, 1)).speed == 2
    assert engine.decide(s, Inputs(NOON, 4)).speed == 3


def test_fan_with_fewer_speeds():
    assert engine.decide(Settings(), Inputs(NOON, 4, speeds=3)).speed == 3


def test_no_reading_counts_as_good():
    d = engine.decide(Settings(), Inputs(NOON, None))
    assert d.speed == 1
    assert "no reading" in d.reason


def test_learned_and_boost():
    s = Settings()
    assert engine.decide(s, Inputs(NOON, 1, learned=1.0)).speed == 2
    assert engine.decide(s, Inputs(NOON, 1, learned=0.4)).speed == 1
    assert engine.decide(s, Inputs(NOON, 2, boost=-1)).speed == 1
    d = engine.decide(s, Inputs(NOON, 1, boost=2))
    assert d.speed == 3
    assert "faster" in d.reason


def test_quiet_comes_first():
    s = Settings(quiet_action=engine.QUIET_SLEEP)
    d = engine.decide(s, Inputs(NOON, 4, has_sleep=True, quiet=True, boost=2))
    assert d.mode == engine.MODE_SLEEP
    assert engine.decide(s, Inputs(NOON, 4, quiet=True)).speed == 1  # no Sleep preset
    off = Settings(quiet_action=engine.QUIET_OFF)
    assert engine.decide(off, Inputs(NOON, 4, quiet=True)).mode == engine.MODE_OFF


def test_away():
    s = Settings(away_speed=1)
    d = engine.decide(s, Inputs(NOON, 2, away=True))
    assert (d.speed, d.context) == (1, engine.CONTEXT_AWAY)
    assert engine.decide(s, Inputs(NOON, 4, away=True)).speed == 4  # poor air still cleaned


def test_bedtime():
    s = Settings(bed_enabled=True, bed_start=time(22), bed_end=time(7), bed_max_speed=2)
    assert engine.decide(s, Inputs(MIDNIGHT, 1, has_sleep=True)).mode == engine.MODE_SLEEP
    poor = engine.decide(s, Inputs(MIDNIGHT, 4, has_sleep=True))
    assert (poor.mode, poor.speed) == (engine.MODE_SPEED, 2)
    assert engine.decide(s, Inputs(NOON, 1, has_sleep=True)).mode == engine.MODE_SPEED
    stuffy = engine.decide(s, Inputs(MIDNIGHT, 1, has_sleep=True, boost=1))
    assert (stuffy.mode, stuffy.speed) == (engine.MODE_SPEED, 2)


def test_bedtime_speed_mode():
    s = Settings(bed_enabled=True, bed_mode=engine.BED_SPEED, bed_max_speed=1)
    d = engine.decide(s, Inputs(MIDNIGHT, 2, has_sleep=True))
    assert (d.mode, d.speed) == (engine.MODE_SPEED, 1)


def test_in_window():
    assert engine.in_window(time(23), time(22), time(7))
    assert engine.in_window(time(6, 59), time(22), time(7))
    assert not engine.in_window(time(7), time(22), time(7))
    assert engine.in_window(time(13), time(12), time(14))
    assert not engine.in_window(time(13), time(12), time(12))


def test_learn_limits():
    learned = [0.0] * 4
    for _ in range(10):
        learned = engine.learn(learned, 2, stuffy=True)
    assert learned == [0.0, 0.0, engine.LEARN_LIMIT, 0.0]
    assert engine.learn(learned, 2, stuffy=False)[2] == engine.LEARN_LIMIT - engine.LEARN_STEP


def test_blocks():
    assert engine.block_of(MIDNIGHT) == 0
    assert engine.block_of(NOON) == 2
    assert engine.block_of(datetime(2026, 1, 1, 23)) == 3


def test_parse_windows():
    windows = engine.parse_windows("13:00-14:00 4\n# a note\n\n22:30 to 1:00 speed 3")
    assert windows == (
        engine.Window(time(13), time(14), 4),
        engine.Window(time(22, 30), time(1), 3),
    )
    assert engine.parse_windows("") == ()
    for bad in ("13:00 4", "13:00-13:00 2", "13:00-14:00 0", "noon-one 3"):
        with pytest.raises(ValueError):
            engine.parse_windows(bad)


def test_cleaning_time():
    s = Settings(cleaning=(engine.Window(time(11), time(13), 4),))
    d = engine.decide(s, Inputs(NOON, 1))
    assert (d.speed, d.context) == (4, engine.CONTEXT_CLEANING)
    assert "Cleaning until 13:00" in d.reason
    assert engine.decide(s, Inputs(NOON, 1, quiet=True)).context == engine.CONTEXT_QUIET
    assert engine.decide(s, Inputs(NOON, 1, away=True)).speed == 4  # cleans while you're out
    capped = Settings(max_speed=3, cleaning=s.cleaning)
    assert engine.decide(capped, Inputs(NOON, 1)).speed == 3
    assert engine.decide(s, Inputs(MIDNIGHT, 1)).context == engine.CONTEXT_AIR


def test_cleaning_beats_bedtime():
    s = Settings(bed_enabled=True, cleaning=(engine.Window(time(0), time(1), 3),))
    d = engine.decide(s, Inputs(MIDNIGHT, 1, has_sleep=True))
    assert (d.mode, d.speed) == (engine.MODE_SPEED, 3)


@pytest.mark.parametrize(
    ("outdoor", "weight", "extra"),
    [
        (None, 75, 0),
        (1, 75, 0),
        (2, 75, 0),
        (3, 75, 1),
        (4, 75, 2),
        (2, 100, 1),
        (4, 100, 3),
        (4, 50, 1),
        (4, 0, 0),
    ],
)
def test_outdoor_extra(outdoor, weight, extra):
    assert engine.outdoor_extra(outdoor, weight) == extra


def test_outdoor_air_speeds_up():
    s = Settings()
    d = engine.decide(s, Inputs(NOON, 1, outdoor=4))
    assert d.speed == 3
    assert "outdoor very poor (+2)" in d.reason
    assert engine.decide(s, Inputs(NOON, 1, outdoor=4, away=True)).speed == 3
    assert engine.decide(s, Inputs(NOON, 1, outdoor=2)).speed == 1

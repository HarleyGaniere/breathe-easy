"""The decisions, with no Home Assistant in them, so they're easy to test."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time

# What the purifier should do
MODE_SPEED = "speed"
MODE_SLEEP = "sleep"
MODE_OFF = "off"

# Why, which also decides whether a lower speed waits before it's used
CONTEXT_AIR = "air"
CONTEXT_AWAY = "away"
CONTEXT_BEDTIME = "bedtime"
CONTEXT_QUIET = "quiet"

# Air quality levels, worst last
GOOD, FAIR, POOR, VERY_POOR = 1, 2, 3, 4
LEVEL_NAMES = {GOOD: "good", FAIR: "fair", POOR: "poor", VERY_POOR: "very_poor"}

# How a sensor's reading is turned into a level
KIND_AUTO = "auto"
KIND_PM25 = "pm25"  # µg/m³
KIND_AQI = "aqi"  # US AQI, 0 to 500
KIND_LEVEL = "level"  # 1 good, 2 fair, 3 poor, 4 very poor (Winix and others)
KINDS = [KIND_AUTO, KIND_PM25, KIND_AQI, KIND_LEVEL]

# US EPA breakpoints (2024): where each level ends
PM25_LIMITS = (9.0, 35.4, 55.4)
AQI_LIMITS = (50, 100, 150)

TEXT_LEVELS = {
    "excellent": GOOD,
    "good": GOOD,
    "fair": FAIR,
    "moderate": FAIR,
    "medium": FAIR,
    "poor": POOR,
    "bad": POOR,
    "unhealthy": POOR,
    "unhealthy_for_sensitive_groups": POOR,
    "very_poor": VERY_POOR,
    "very_bad": VERY_POOR,
    "very_unhealthy": VERY_POOR,
    "hazardous": VERY_POOR,
}

QUIET_SLEEP = "sleep"
QUIET_LOWEST = "lowest"
QUIET_OFF = "off"
QUIET_ACTIONS = [QUIET_SLEEP, QUIET_LOWEST, QUIET_OFF]

BED_SLEEP = "sleep"
BED_SPEED = "speed"
BED_MODES = [BED_SLEEP, BED_SPEED]

# Times of day that learn separately: night, morning, afternoon, evening
BLOCKS = ["night", "morning", "afternoon", "evening"]
LEARN_STEP = 0.5  # how far one "It's stuffy" or "Too loud" moves its time of day
LEARN_LIMIT = 2.0  # never more than this many speeds up or down


@dataclass(frozen=True)
class Settings:
    """How one room's purifier should behave."""

    base_speed: int = 1  # speed when the air is good
    max_speed: int = 4
    bed_enabled: bool = False
    bed_start: time = time(22, 0)
    bed_end: time = time(7, 0)
    bed_mode: str = BED_SLEEP
    bed_max_speed: int = 2
    quiet_action: str = QUIET_SLEEP
    away_speed: int = 1


@dataclass(frozen=True)
class Inputs:
    """What's going on right now."""

    now: datetime  # local time
    level: int | None  # air quality level, None if there's no reading
    speeds: int = 4  # how many speeds the purifier has
    has_sleep: bool = False  # it has a Sleep preset
    quiet: bool = False
    away: bool = False
    learned: float = 0.0  # learned speed change for this time of day
    boost: int = 0  # short-term change from the buttons


@dataclass(frozen=True)
class Decision:
    """What the purifier should do, and why."""

    mode: str
    speed: int | None
    context: str
    reason: str


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def block_of(now: datetime) -> int:
    """Which time of day this is: 0 night, 1 morning, 2 afternoon, 3 evening."""
    return now.hour // 6


def in_window(now: time, start: time, end: time) -> bool:
    """True between start and end, including windows that cross midnight."""
    if start == end:
        return False
    if start < end:
        return start <= now < end
    return now >= start or now < end


def parse_clock(value: str | time) -> time:
    if isinstance(value, time):
        return value
    parts = [int(p) for p in str(value).split(":")]
    if len(parts) < 2 or len(parts) > 3:
        raise ValueError(f"Not a time: {value}")
    return time(*parts)


def _number(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _by_limits(value: float, limits: tuple[float, float, float]) -> int:
    for level, limit in enumerate(limits, start=GOOD):
        if value <= limit:
            return level
    return VERY_POOR


def reading_level(
    state: str, unit: str | None = None, device_class: str | None = None, kind: str = KIND_AUTO
) -> int | None:
    """Turn one sensor reading into an air quality level, or None if it can't be read."""
    text = str(state).strip().lower().replace(" ", "_").replace("-", "_")
    if text in TEXT_LEVELS:
        return TEXT_LEVELS[text]
    value = _number(state)
    if value is None or value < 0:
        return None
    if kind == KIND_AUTO:
        if device_class == "pm25" or (unit or "").lower() in ("µg/m³", "μg/m³", "ug/m3"):
            kind = KIND_PM25
        elif value <= 4 and float(value).is_integer() and not unit:
            kind = KIND_LEVEL  # a small whole number with no unit is a level
        else:
            kind = KIND_AQI
    if kind == KIND_PM25:
        return _by_limits(value, PM25_LIMITS)
    if kind == KIND_AQI:
        return _by_limits(value, AQI_LIMITS)
    return int(clamp(round(value), GOOD, VERY_POOR))


def worst_level(levels: list[int | None]) -> int | None:
    known = [level for level in levels if level is not None]
    return max(known) if known else None


def learn(learned: list[float], block: int, stuffy: bool) -> list[float]:
    """One "It's stuffy" (or "Too loud") press for this time of day."""
    out = list(learned)
    step = LEARN_STEP if stuffy else -LEARN_STEP
    out[block] = clamp(out[block] + step, -LEARN_LIMIT, LEARN_LIMIT)
    return out


def decide(settings: Settings, inputs: Inputs) -> Decision:
    """Pick the mode and speed for right now."""
    top = int(clamp(min(settings.max_speed, inputs.speeds), 1, inputs.speeds))

    def speed(value: float) -> int:
        return int(clamp(round(value), 1, top))

    if inputs.quiet:
        if settings.quiet_action == QUIET_OFF:
            return Decision(MODE_OFF, None, CONTEXT_QUIET, "Quiet time: off")
        if settings.quiet_action == QUIET_SLEEP and inputs.has_sleep:
            return Decision(MODE_SLEEP, None, CONTEXT_QUIET, "Quiet time: sleep mode")
        return Decision(MODE_SPEED, 1, CONTEXT_QUIET, "Quiet time: lowest speed")

    level = inputs.level if inputs.level is not None else GOOD
    change = round(inputs.learned) + inputs.boost
    wanted = speed(settings.base_speed + (level - GOOD) + change)
    air = LEVEL_NAMES[level].replace("_", " ")
    if inputs.level is None:
        air = "unknown (no reading)"

    if inputs.away and level < POOR:
        return Decision(
            MODE_SPEED, speed(settings.away_speed), CONTEXT_AWAY, f"Nobody home, air {air}"
        )

    if settings.bed_enabled and in_window(inputs.now.time(), settings.bed_start, settings.bed_end):
        bed_top = min(wanted, speed(settings.bed_max_speed))
        if level >= POOR:
            return Decision(MODE_SPEED, bed_top, CONTEXT_BEDTIME, f"Bedtime, but the air is {air}")
        if settings.bed_mode == BED_SLEEP and inputs.has_sleep and inputs.boost <= 0:
            return Decision(MODE_SLEEP, None, CONTEXT_BEDTIME, "Bedtime: sleep mode")
        return Decision(MODE_SPEED, bed_top, CONTEXT_BEDTIME, f"Bedtime, air {air}")

    reason = f"Air {air}"
    if change > 0:
        reason += f", {change} faster than usual"
    elif change < 0:
        reason += f", {-change} slower than usual"
    return Decision(MODE_SPEED, wanted, CONTEXT_AIR, reason)

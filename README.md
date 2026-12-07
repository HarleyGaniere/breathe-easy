# Breathe Easy for Home Assistant

Runs each air purifier by the air in its room: faster when the air gets worse, quieter at bedtime, and out of the way while you're recording or asleep.

A purifier's own Auto mode only looks at its own sensor and knows nothing about your day. Breathe Easy reads the air quality sensors you pick for the room, sets the purifier's speed from them, and learns from two buttons, **It's stuffy** and **Too loud**, how your household likes each room at each time of day.

It works with any purifier that appears in Home Assistant as a `fan` entity with speeds, such as Winix, Levoit, Coway, Philips or a homemade one, and any air quality sensor: PM2.5, US AQI, or a simple good, fair or poor level.

## Features

* **Follows the air.** Each step worse (good, fair, poor, very poor) adds one speed on top of the speed you choose for clean air. With several sensors in a room, the worst reading wins. It speeds up right away, but only slows down after the air has stayed better for a while (10 minutes by default), so it doesn't hunt up and down.
* **It's stuffy and Too loud.** Two buttons that change the speed right away (for 30 minutes by default) and teach it for next time. It learns separately for night, morning, afternoon and evening, so "too loud" at night doesn't make the afternoon quieter.
* **Outdoor air.** Add AirNow, a weather service's air quality or your own outdoor sensor, and bad outdoor air such as wildfire smoke speeds the purifier up before it gets inside. At the default 75% influence, fair outdoor air adds nothing, poor adds one speed and very poor adds two. The room's own sensor still decides most of it.
* **Cleaning times.** Run faster at set times to pull in dust, one per line as `start-end speed`, for example `13:00-14:00 4` for an hour at speed 4 after lunch. It runs at least that fast, or faster if the air needs it. Cleaning times come before bedtime and nobody home, so a cleaning time while everyone's out is a good way to get it done without the noise. Only quiet time comes first.
* **Bedtime.** Between two times you choose, it switches to the purifier's Sleep mode, or keeps running normally but no faster than a limit. If the air turns poor during the night it still speeds up, up to that limit. It changes exactly when bedtime starts and ends.
* **Quiet time.** Pick any switch, input boolean or binary sensor, such as a Recording switch, and while it's on the purifier goes to Sleep mode, its lowest speed, or off. Quiet time comes before everything else.
* **Nobody home.** Pick people or device trackers, and while all of them are away it runs at a low speed you choose, unless the air is poor.
* **Leaves you in charge.** When someone changes the purifier with its own buttons or app, it pauses for an hour (you choose how long) instead of fighting them. The Automatic control switch turns it off completely.
* **PlasmaWave off.** For Winix purifiers, an option turns PlasmaWave off after every change, so a unit that gets reset doesn't quietly turn it back on.
* **One device or two.** By default Breathe Easy gets its own device next to the purifier's. Turn on Show on the purifier's device and its buttons, status and switch appear on the purifier's own device instead, so each room shows one device with everything in it.
* **Safe by design.** An unavailable purifier or sensor changes nothing, a missing reading counts as clean air, and it only sends a command when the purifier isn't already doing what it should.

## Install

### With the Marketplace (Home Assistant 2026.11 and Later)

1. Open **Settings, Marketplace** and search for **Breathe Easy**.
2. Install it and follow the setup prompts.

### With HACS (Older Home Assistant Versions)

1. Open HACS and search for **Breathe Easy**.
2. Download it and restart Home Assistant.

### If It Doesn't Show Up in a Search

Add it by its address instead:

* **Marketplace:** choose **Add from link** (needs a connected GitHub account) and enter `HarleyGaniere/breathe-easy`.
* **HACS:** open the menu, choose **Custom repositories**, and add `https://github.com/HarleyGaniere/breathe-easy` as type **Integration**.

### Manually (Also for Container Installs)

1. Copy the folder `custom_components/breathe_easy` into the `custom_components` folder inside your Home Assistant configuration folder. For a container install this is the folder you mount at `/config`.
2. Restart Home Assistant.

### Add It

1. Go to **Settings, Devices & services, Add integration** and search for **Breathe Easy**.
2. Name it after the room, pick the purifier, and pick the room's air quality sensors (the purifier's own count).
3. Open **Configure** for bedtime, quiet time, nobody home and the rest.

Add it once for each purifier.

## Settings

All settings are on one screen, in sections:

* **Air Quality and Speed:** the sensors, what they measure (automatic works for most), the speed when the air is good, the highest speed, and how long to wait before slowing down.
* **Outdoor Air:** outdoor air quality sensors and how much they count (0 to 100%).
* **Cleaning Times:** one per line, like `13:00-14:00 4`. Times can cross midnight.
* **Bedtime:** on or off, start and end times, Sleep mode or a speed limit, and the highest speed at bedtime.
* **Quiet Time:** the switch to watch and what to do while it's on.
* **Nobody Home:** the people to watch and the speed while they're all away.
* **More:** how long a button press lasts, how long to pause after a manual change, Keep PlasmaWave off, and Show on the purifier's device.

### How Sensors Are Read

| Reading | Good | Fair | Poor | Very poor |
| --- | --- | --- | --- | --- |
| PM2.5 (µg/m³) | up to 9 | up to 35.4 | up to 55.4 | above |
| US AQI | up to 50 | up to 100 | up to 150 | above |
| Level | 1 | 2 | 3 | 4 |
| Text | good, excellent | fair, moderate | poor, bad, unhealthy | very poor, hazardous |

Automatic picks PM2.5 for sensors in µg/m³, Level for small whole numbers with no unit (like Winix's air quality sensor), and US AQI otherwise. If a sensor is read wrong, choose what it measures in the settings.

## Entities

For each purifier the integration creates one device (or, with Show on the purifier's device, adds to the purifier's own device) with:

* `sensor.<name>_status`: what the purifier is set to do and why. Its attributes show the mode, speed, any button boost, a pause, what it has learned for each time of day, and the outdoor air quality.
* `sensor.<name>_air_quality`: the worst level among the room's sensors.
* `switch.<name>_automatic_control`: on, it runs the purifier; off, it leaves it alone. Remembered across restarts.
* `button.<name>_it_s_stuffy` and `button.<name>_too_loud`: faster or quieter now, and learned for next time.
* `button.<name>_reset_learning`: forget what the buttons have taught it.

## How the Purifier Is Controlled

Speeds are counted from the purifier's own steps, so speed 1 on a Winix with four speeds is 25% and speed 4 is 100%. Sleep mode uses the purifier's preset with "sleep" in its name; a purifier without one uses its lowest speed instead. A purifier in Auto mode is switched to the speed Breathe Easy picks. Changes it makes itself, and changes reported within 90 seconds of one of them, never count as someone changing it by hand.

## Not Included Yet

* A cooking boost that speeds up the nearest purifier when another room's sensor jumps.
* Filter reminders. For now, use the purifier's own filter life sensor.

## Development

```bash
python -m venv venv && . venv/bin/activate
pip install pytest-homeassistant-custom-component ruff
pytest
```

The decisions live in `custom_components/breathe_easy/engine.py` and have no Home Assistant dependency, so they're easy to test and reuse.

## License

GPL-3.0, see `LICENSE`.

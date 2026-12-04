# Release Notes - Version 0.3.0

Control the Leakomatic valve from Home Assistant. The complete list of changes is in the [changelog](CHANGELOG.md).

## Breaking change: the valve is a valve entity

The **Valve** binary sensor is replaced by a **Valve** entity that can be opened and closed:

| Before | Now |
|---|---|
| `binary_sensor.leakomatic_valve`, `on` = open, `off` = closed | `valve.leakomatic_valve`, `open` or `closed` |

When Home Assistant starts, the old entity is removed and the new one gets the same ID in the `valve` domain: only `binary_sensor.` changes to `valve.`. Update automations, scripts and dashboards that use it, including conditions on `on`/`off`, which become `open`/`closed`.

## Added

- **Open and close the valve.** For example, shut off the water when another moisture sensor detects water; the README has an example automation. The valve shows *opening* or *closing* until the device confirms.
- **Valve and mode are kept apart.** Closing the valve does not change the Mode select: it keeps showing Home, Away or Pause, and opening the valve returns the device to that mode. A mode chosen while the valve is closed is used when the valve is opened, so changing the mode never turns the water on. The mode the device itself reports is in the new `device_mode` attribute.
- If the device closed the valve itself after an alarm, reset the alarm first; opening it from Home Assistant fails with an error that says so.

Valve control uses the device's *closed* mode, which Leakomatic does not document. It has been tested on the M4i; please report if it does not work on your model.

## Installation

1. Update under **Settings → Updates** (Marketplace or HACS), or copy `custom_components/leakomatic` from this release into your Home Assistant configuration.
2. Restart Home Assistant.

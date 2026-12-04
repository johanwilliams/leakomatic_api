"""Mode and valve state of one Leakomatic device.

Leakomatic keeps both in one value: closing the valve is mode 4 (closed). In
Home Assistant they are separate. The Mode select shows the chosen mode (home,
away or pause), the mode the device runs in while the water is on, and the
Valve shows open or closed. The chosen mode is kept while the valve is closed,
and opening the valve sets it again.

The chosen mode follows every selectable mode the device reports, and is
saved so that it survives a restart while the valve is closed.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from homeassistant.core import callback

from .const import SELECTABLE_MODES, VALVE_CLOSED_BIT, DeviceMode

_LOGGER = logging.getLogger(__name__)


class LeakomaticDeviceState:
    """The device's reported mode and valve, and the mode chosen in Home Assistant.

    Attributes:
        device_id: The Leakomatic device ID.
        mode: The mode the device reports, or None if missing or unknown.
        port_state: The device's port state as reported (may be invalid).
        chosen_mode: The selectable mode to run in while the water is on, or
            None if it is not known.
    """

    def __init__(
        self,
        device_id: str,
        device_data: dict[str, Any],
        chosen_mode: DeviceMode | None,
        on_chosen_mode_changed: Callable[[], None],
    ) -> None:
        """Start from the device data at setup and the saved chosen mode."""
        self.device_id = device_id
        self.mode: DeviceMode | None = None
        self.port_state: Any = None
        self.chosen_mode = chosen_mode
        self._on_chosen_mode_changed = on_chosen_mode_changed
        self._listeners: list[Callable[[], None]] = []
        self.async_update(device_data)

    @property
    def valve_closed(self) -> bool | None:
        """Whether the valve is closed, or None if the port state is missing or invalid."""
        try:
            return bool(int(self.port_state) & VALVE_CLOSED_BIT)
        except (TypeError, ValueError):
            return None

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call listener when anything changes. Returns a function that removes it."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def async_update(self, data: dict[str, Any]) -> None:
        """Take mode and port_state from device data or a websocket message.

        Keys that are missing or None keep their current value.
        """
        changed = False

        if data.get("mode") is not None:
            mode = DeviceMode.parse(data["mode"])
            if mode is None:
                _LOGGER.warning("%s: Unknown mode from Leakomatic: %s", self.device_id, data["mode"])
            if mode != self.mode:
                self.mode = mode
                changed = True
                if mode in SELECTABLE_MODES:
                    self._set_chosen_mode(mode)
                elif mode in (DeviceMode.OPEN, DeviceMode.UNKNOWN):
                    _LOGGER.warning(
                        "%s: The device is in mode %s, which cannot be chosen in Home Assistant "
                        "and may be without leak protection",
                        self.device_id,
                        mode.option,
                    )

        if data.get("port_state") is not None and data["port_state"] != self.port_state:
            self.port_state = data["port_state"]
            changed = True
            if self.valve_closed is None:
                _LOGGER.warning("%s: Invalid port state value: %s", self.device_id, self.port_state)

        if changed:
            self._notify()

    @callback
    def async_choose_mode(self, mode: DeviceMode) -> None:
        """Keep mode as the chosen mode without sending it (used while the valve is closed)."""
        if self._set_chosen_mode(mode):
            self._notify()

    def _set_chosen_mode(self, mode: DeviceMode) -> bool:
        if mode == self.chosen_mode:
            return False
        self.chosen_mode = mode
        self._on_chosen_mode_changed()
        return True

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

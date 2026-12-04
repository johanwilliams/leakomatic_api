"""Support for the Leakomatic valve.

The valve opens and closes from Home Assistant. Leakomatic has no valve
command: closing sets the device's mode 4 (closed), and opening sets the
chosen mode (home, away or pause) again. See device_state.py.
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.valve import ValveDeviceClass, ValveEntity, ValveEntityFeature
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later

from .common import LeakomaticEntity, log_with_entity
from .const import DOMAIN, VALVE_CONFIRM_TIMEOUT, DeviceMode
from .device_state import LeakomaticDeviceState
from .models import LeakomaticConfigEntry

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: LeakomaticConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up a Valve for each device."""
    data = config_entry.runtime_data
    async_add_entities(
        LeakomaticValve(device_info, device_id, data.device_states[device_id], data.client)
        for device_id, device_info in data.device_infos.items()
    )


class LeakomaticValve(LeakomaticEntity, ValveEntity):
    """The device's water valve: open or closed.

    The state comes from bit 7 of the device's port_state. After a command the
    valve shows opening or closing until the device confirms, or until
    VALVE_CONFIRM_TIMEOUT has passed.
    """

    _attr_device_class = ValveDeviceClass.WATER
    _attr_supported_features = ValveEntityFeature.OPEN | ValveEntityFeature.CLOSE
    _attr_reports_position = False

    def __init__(
        self,
        device_info: dict[str, Any],
        device_id: str,
        state: LeakomaticDeviceState,
        client: Any,
    ) -> None:
        """Initialize the valve entity."""
        super().__init__(
            device_info=device_info,
            device_id=device_id,
            device_data=None,
            key="valve",
            icon=None,  # The water valve's own open/closed icons
        )
        self._state = state
        self._client = client
        self._closed = state.valve_closed
        # While waiting for the device: True when closing, False when opening
        self._target_closed: bool | None = None
        self._cancel_timeout: CALLBACK_TYPE | None = None

    async def async_added_to_hass(self) -> None:
        """Follow the device state."""
        await super().async_added_to_hass()
        self.async_on_remove(self._state.async_add_listener(self._handle_state_change))
        self.async_on_remove(self._stop_waiting)

    @property
    def is_closed(self) -> bool | None:
        """Whether the valve is closed, or None if unknown."""
        return self._state.valve_closed

    @property
    def is_closing(self) -> bool:
        return self._target_closed is True

    @property
    def is_opening(self) -> bool:
        return self._target_closed is False

    async def async_close_valve(self, **kwargs: Any) -> None:
        """Close the valve by setting mode 4 (closed)."""
        if self._state.mode == DeviceMode.CLOSED and self._state.valve_closed:
            return
        log_with_entity(_LOGGER, logging.DEBUG, self, "Closing the valve")
        if not await self._client.async_change_mode(DeviceMode.CLOSED, self._device_id):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="valve_close_failed")
        self._wait_for(closed=True)

    async def async_open_valve(self, **kwargs: Any) -> None:
        """Open the valve by setting the chosen mode again, or home if it is not known."""
        if self._state.mode != DeviceMode.CLOSED:
            if self._state.valve_closed:
                # Closed by the device itself after an alarm: changing the mode does not open it.
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="valve_closed_by_alarm")
            return

        mode = self._state.chosen_mode or DeviceMode.HOME
        log_with_entity(_LOGGER, logging.DEBUG, self, "Opening the valve in mode %s", mode.option)
        if not await self._client.async_change_mode(mode, self._device_id):
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="valve_open_failed",
                translation_placeholders={"mode": mode.option},
            )
        self._wait_for(closed=False)

    @callback
    def _wait_for(self, closed: bool) -> None:
        """Show opening/closing until the device reports the valve as closed or open."""
        self._stop_waiting()
        if self._state.valve_closed == closed:
            return
        self._target_closed = closed
        self._cancel_timeout = async_call_later(self.hass, VALVE_CONFIRM_TIMEOUT, self._confirm_timed_out)
        self.async_write_ha_state()

    @callback
    def _stop_waiting(self) -> None:
        self._target_closed = None
        if self._cancel_timeout is not None:
            self._cancel_timeout()
            self._cancel_timeout = None

    @callback
    def _confirm_timed_out(self, _now: Any) -> None:
        self._cancel_timeout = None
        log_with_entity(
            _LOGGER,
            logging.WARNING,
            self,
            "The device did not report the valve as %s within %s seconds",
            "closed" if self._target_closed else "open",
            VALVE_CONFIRM_TIMEOUT,
        )
        self._target_closed = None
        self.async_write_ha_state()

    @callback
    def _handle_state_change(self) -> None:
        closed = self._state.valve_closed
        if closed != self._closed:
            log_with_entity(_LOGGER, logging.DEBUG, self, "Valve is now %s", {True: "closed", False: "open"}.get(closed, "unknown"))
            self._closed = closed
        if self._target_closed is not None and closed == self._target_closed:
            self._stop_waiting()
        self.async_write_ha_state()

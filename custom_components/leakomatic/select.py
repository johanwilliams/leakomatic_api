"""Support for Leakomatic select entities.

This module implements the select platform for the Leakomatic integration.
It provides select entities for:
- Device mode (Home/Away/Pause)
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .common import LeakomaticEntity, log_with_entity
from .const import DOMAIN, SELECTABLE_MODES, DeviceMode
from .device_state import LeakomaticDeviceState
from .models import LeakomaticConfigEntry

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: LeakomaticConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up a Mode select for each device."""
    _LOGGER.debug("Setting up Leakomatic select entities for config entry: %s", config_entry.entry_id)
    data = config_entry.runtime_data
    async_add_entities(
        ModeSelect(device_info, device_id, data.device_states[device_id], data.client)
        for device_id, device_info in data.device_infos.items()
    )


class ModeSelect(LeakomaticEntity, SelectEntity):
    """The device's mode: home, away or pause.

    This is the chosen mode, the one the device runs in while the water is on.
    It stays the same while the valve is closed (Leakomatic's mode 4), and a
    mode chosen then is only kept: it is sent when the valve is opened, so
    changing the mode never turns the water on. The device's own mode is in
    the device_mode attribute.
    """

    def __init__(
        self,
        device_info: dict[str, Any],
        device_id: str,
        state: LeakomaticDeviceState,
        client: Any,
    ) -> None:
        """Initialize the mode select entity."""
        super().__init__(
            device_info=device_info,
            device_id=device_id,
            device_data=None,
            key="mode",
            icon="mdi:home",
        )
        self._attr_options = [mode.option for mode in SELECTABLE_MODES]
        self._attr_entity_category = EntityCategory.CONFIG
        self._state = state
        self._client = client

    async def async_added_to_hass(self) -> None:
        """Follow the device state."""
        await super().async_added_to_hass()
        self.async_on_remove(self._state.async_add_listener(self._handle_state_change))

    @property
    def current_option(self) -> str | None:
        """The chosen mode, or None (unknown) if it is not known.

        Also unknown while the device is in mode open or unknown: those cannot
        be chosen here, and may be without leak protection.
        """
        if self._state.mode in (DeviceMode.OPEN, DeviceMode.UNKNOWN):
            return None
        mode = self._state.chosen_mode
        return mode.option if mode is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The mode the device reports (home, away, pause, open, closed, unknown)."""
        mode = self._state.mode
        return {"device_mode": mode.option if mode is not None else None}

    async def async_select_option(self, option: str) -> None:
        """Change the mode, or only keep it while the valve is closed."""
        mode = DeviceMode.from_string(option)
        if self._state.mode == DeviceMode.CLOSED:
            log_with_entity(_LOGGER, logging.DEBUG, self, "Valve closed: keeping mode %s until it is opened", option)
            self._state.async_choose_mode(mode)
            return

        log_with_entity(_LOGGER, logging.DEBUG, self, "Changing mode to %s", option)
        if not await self._client.async_change_mode(option, self._device_id):
            # The client has logged why. Tell the caller (UI, automation, script).
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="change_mode_failed",
                translation_placeholders={"mode": option},
            )

    @callback
    def _handle_state_change(self) -> None:
        self.async_write_ha_state()

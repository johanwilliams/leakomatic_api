"""HA-535: the valve opens and closes from Home Assistant, separate from the mode.

Leakomatic closes the valve with mode 4 (closed). In Home Assistant the Mode
select keeps the chosen mode (home, away, pause) while the valve is closed,
and opening the valve sets that mode again.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.leakomatic.const import DOMAIN, VALVE_CONFIRM_TIMEOUT, DeviceMode
from custom_components.leakomatic.leakomatic_client import LeakomaticClient

from .conftest import MockLeakomatic, device_updated_message, make_device_data, ws_message

VALVE = "valve.leakomatic_valve"
MODE = "select.leakomatic_mode"
OPEN = 0
CLOSED = 128


def _status(mode: int, port_state: int) -> dict:
    return ws_message("status_message", "SERIAL-A", mode=mode, port_state=port_state, rssi=-60)


async def _valve(hass: HomeAssistant, service: str) -> None:
    await hass.services.async_call("valve", service, {"entity_id": VALVE}, blocking=True)


async def _select(hass: HomeAssistant, option: str) -> None:
    await hass.services.async_call("select", "select_option", {"entity_id": MODE, "option": option}, blocking=True)


async def _flush_saves(hass: HomeAssistant) -> None:
    """Write the delayed saves now, as Home Assistant does when it stops."""
    hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)
    await hass.async_block_till_done()


def _storage(config_entry: MockConfigEntry, modes: dict[str, int]) -> dict:
    return {"version": 1, "minor_version": 1, "key": f"{DOMAIN}.{config_entry.entry_id}", "data": modes}


# --- Closing and opening


@pytest.mark.parametrize("devices", [{"1001": make_device_data("1001", "SERIAL-A", mode=1)}])
async def test_close_keeps_the_mode(hass: HomeAssistant, setup_integration: MockLeakomatic) -> None:
    """Closing sends mode 4; the select still shows away, the device's mode is in an attribute."""
    await _valve(hass, "close_valve")

    setup_integration.client.async_change_mode.assert_awaited_once_with(DeviceMode.CLOSED, "1001")
    assert hass.states.get(VALVE).state == "closing"

    setup_integration.send(_status(4, CLOSED))

    assert hass.states.get(VALVE).state == "closed"
    mode = hass.states.get(MODE)
    assert mode.state == "away"
    assert mode.attributes["device_mode"] == "closed"


@pytest.mark.parametrize("devices", [{"1001": make_device_data("1001", "SERIAL-A", mode=2)}])
async def test_open_sets_the_chosen_mode_again(hass: HomeAssistant, setup_integration: MockLeakomatic) -> None:
    setup_integration.send(_status(4, CLOSED))

    await _valve(hass, "open_valve")

    setup_integration.client.async_change_mode.assert_awaited_once_with(DeviceMode.PAUSE, "1001")
    assert hass.states.get(VALVE).state == "opening"

    setup_integration.send(device_updated_message("SERIAL-A", 1001, mode=2, port_state=OPEN))

    assert hass.states.get(VALVE).state == "open"
    assert hass.states.get(MODE).attributes["device_mode"] == "pause"


async def test_mode_chosen_while_closed_is_only_kept(hass: HomeAssistant, setup_integration: MockLeakomatic) -> None:
    """Changing the mode never turns the water on: it is sent when the valve is opened."""
    setup_integration.send(_status(4, CLOSED))

    await _select(hass, "away")

    setup_integration.client.async_change_mode.assert_not_awaited()
    assert hass.states.get(MODE).state == "away"
    assert hass.states.get(VALVE).state == "closed"

    await _valve(hass, "open_valve")
    setup_integration.client.async_change_mode.assert_awaited_once_with(DeviceMode.AWAY, "1001")


async def test_mode_change_while_open_is_sent(hass: HomeAssistant, setup_integration: MockLeakomatic) -> None:
    await _select(hass, "away")

    setup_integration.client.async_change_mode.assert_awaited_once_with("away", "1001")


async def test_valve_closed_by_alarm_cannot_be_opened(hass: HomeAssistant, setup_integration: MockLeakomatic) -> None:
    """Closed by the device after an alarm (mode is not 4): changing the mode would not open it."""
    setup_integration.send(_status(1, CLOSED))

    with pytest.raises(HomeAssistantError) as err:
        await _valve(hass, "open_valve")

    assert err.value.translation_key == "valve_closed_by_alarm"
    setup_integration.client.async_change_mode.assert_not_awaited()


async def test_open_when_open_and_close_when_closed_do_nothing(
    hass: HomeAssistant, setup_integration: MockLeakomatic
) -> None:
    await _valve(hass, "open_valve")
    setup_integration.send(_status(4, CLOSED))
    await _valve(hass, "close_valve")

    setup_integration.client.async_change_mode.assert_not_awaited()


async def test_failed_close_raises(hass: HomeAssistant, setup_integration: MockLeakomatic) -> None:
    setup_integration.client.async_change_mode.return_value = False

    with pytest.raises(HomeAssistantError) as err:
        await _valve(hass, "close_valve")

    assert err.value.translation_key == "valve_close_failed"
    assert hass.states.get(VALVE).state == "open"


async def test_failed_open_raises(hass: HomeAssistant, setup_integration: MockLeakomatic) -> None:
    setup_integration.send(_status(4, CLOSED))
    setup_integration.client.async_change_mode.return_value = False

    with pytest.raises(HomeAssistantError) as err:
        await _valve(hass, "open_valve")

    assert err.value.translation_key == "valve_open_failed"
    assert err.value.translation_placeholders == {"mode": "home"}
    assert hass.states.get(VALVE).state == "closed"


async def test_unconfirmed_close_times_out(
    hass: HomeAssistant, setup_integration: MockLeakomatic, caplog: pytest.LogCaptureFixture
) -> None:
    await _valve(hass, "close_valve")
    assert hass.states.get(VALVE).state == "closing"

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=VALVE_CONFIRM_TIMEOUT + 1))
    await hass.async_block_till_done()

    assert hass.states.get(VALVE).state == "open"
    assert "did not report the valve as closed" in caplog.text


# --- The chosen mode across restarts and unusual modes


@pytest.mark.parametrize("devices", [{"1001": make_device_data("1001", "SERIAL-A", mode=4, port_state=CLOSED)}])
async def test_chosen_mode_survives_restart(
    hass: HomeAssistant, hass_storage: dict, config_entry: MockConfigEntry, mock_leakomatic: MockLeakomatic
) -> None:
    hass_storage[f"{DOMAIN}.{config_entry.entry_id}"] = _storage(config_entry, {"1001": 1})
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(MODE).state == "away"
    assert hass.states.get(VALVE).state == "closed"

    await _valve(hass, "open_valve")
    mock_leakomatic.client.async_change_mode.assert_awaited_once_with(DeviceMode.AWAY, "1001")


@pytest.mark.parametrize("devices", [{"1001": make_device_data("1001", "SERIAL-A", mode=4, port_state=CLOSED)}])
async def test_without_a_chosen_mode_open_uses_home(hass: HomeAssistant, setup_integration: MockLeakomatic) -> None:
    """Closed when the integration started, with nothing saved: the mode is unknown, opening uses home."""
    assert hass.states.get(MODE).state == "unknown"

    await _valve(hass, "open_valve")

    setup_integration.client.async_change_mode.assert_awaited_once_with(DeviceMode.HOME, "1001")


async def test_chosen_mode_is_saved(
    hass: HomeAssistant, hass_storage: dict, config_entry: MockConfigEntry, setup_integration: MockLeakomatic
) -> None:
    setup_integration.send(device_updated_message("SERIAL-A", 1001, mode=2))
    await _flush_saves(hass)

    assert hass_storage[f"{DOMAIN}.{config_entry.entry_id}"]["data"] == {"1001": 2}


@pytest.mark.parametrize("mode", [3, 5])
async def test_open_or_unknown_mode_shows_unknown(
    hass: HomeAssistant, setup_integration: MockLeakomatic, caplog: pytest.LogCaptureFixture, mode: int
) -> None:
    """Modes 3 and 5 cannot be chosen: the select is unknown and a warning is logged, the chosen mode is kept."""
    with caplog.at_level(logging.WARNING):
        setup_integration.send(_status(mode, OPEN))

    state = hass.states.get(MODE)
    assert state.state == "unknown"
    assert state.attributes["device_mode"] == DeviceMode(mode).option
    assert "may be without leak protection" in caplog.text

    # Choosing a mode sends it, which takes the device out of mode 3 or 5
    await _select(hass, "away")
    setup_integration.client.async_change_mode.assert_awaited_once_with("away", "1001")


async def test_valve_follows_device_updated(hass: HomeAssistant, setup_integration: MockLeakomatic) -> None:
    """Both status_message and device_updated carry the valve state."""
    setup_integration.send(device_updated_message("SERIAL-A", 1001, port_state=CLOSED))
    assert hass.states.get(VALVE).state == "closed"

    setup_integration.send(_status(0, OPEN))
    assert hass.states.get(VALVE).state == "open"


async def test_mode_follows_status_message(hass: HomeAssistant, setup_integration: MockLeakomatic) -> None:
    setup_integration.send(_status(2, OPEN))
    assert hass.states.get(MODE).state == "pause"


async def test_old_valve_binary_sensor_becomes_the_valve(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, config_entry: MockConfigEntry, mock_leakomatic: MockLeakomatic
) -> None:
    """The binary sensor is removed and the valve gets its object ID: only the domain changes."""
    config_entry.add_to_hass(hass)
    old = entity_registry.async_get_or_create(
        "binary_sensor", DOMAIN, "1001_valve", config_entry=config_entry, suggested_object_id="garage_valve"
    )

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert entity_registry.async_get(old.entity_id) is None
    assert entity_registry.async_get_entity_id("valve", DOMAIN, "1001_valve") == "valve.garage_valve"
    assert hass.states.get("valve.garage_valve").state == "open"


async def test_existing_valve_entity_is_renamed(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, config_entry: MockConfigEntry, mock_leakomatic: MockLeakomatic
) -> None:
    """A valve entity left from an earlier install of 0.3.0 gets the binary sensor's object ID too."""
    config_entry.add_to_hass(hass)
    entity_registry.async_get_or_create(
        "binary_sensor", DOMAIN, "1001_valve", config_entry=config_entry, suggested_object_id="leakomatic_valve"
    )
    entity_registry.async_get_or_create(
        "valve", DOMAIN, "1001_valve", config_entry=config_entry, suggested_object_id="garage_leakomatic_ventil"
    )

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert entity_registry.async_get_entity_id("valve", DOMAIN, "1001_valve") == "valve.leakomatic_valve"
    assert hass.states.get("valve.garage_leakomatic_ventil") is None


async def test_saved_modes_are_deleted_with_the_entry(
    hass: HomeAssistant, hass_storage: dict, config_entry: MockConfigEntry, setup_integration: MockLeakomatic
) -> None:
    key = f"{DOMAIN}.{config_entry.entry_id}"
    setup_integration.send(device_updated_message("SERIAL-A", 1001, mode=1))
    await _flush_saves(hass)
    assert key in hass_storage

    await hass.config_entries.async_remove(config_entry.entry_id)
    await hass.async_block_till_done()

    assert key not in hass_storage


# --- The client


@pytest.mark.parametrize(
    ("mode", "sent"),
    [("away", 1), (DeviceMode.CLOSED, 4), (DeviceMode.PAUSE, 2)],
)
async def test_client_sends_the_numeric_mode(mode: str | DeviceMode, sent: int) -> None:
    client = LeakomaticClient("user@example.com", "secret")
    with patch.object(client, "_async_make_request", AsyncMock(return_value=True)) as request:
        assert await client.async_change_mode(mode, "1001") is True

    assert request.await_args.kwargs["data"] == {"mode": sent}
    assert request.await_args.kwargs["endpoint"] == "change_mode.json"


@pytest.mark.parametrize("mode", ["closed", "open", "unknown", "bogus"])
async def test_client_refuses_modes_that_cannot_be_chosen(mode: str) -> None:
    """Only home, away and pause are accepted as names; closing the valve goes through DeviceMode.CLOSED."""
    client = LeakomaticClient("user@example.com", "secret")
    with patch.object(client, "_async_make_request", AsyncMock(return_value=True)) as request:
        assert await client.async_change_mode(mode, "1001") is False

    request.assert_not_awaited()

"""Firmware check and install buttons, UPnP and DFS switches, and their events."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.core import Context, Event, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import async_capture_events

from custom_components.ha_linksys_routers.const import (
    DOMAIN,
    EVENT_BUS_NAME,
    OPT_ALLOW_FIRMWARE_INSTALL,
)
from custom_components.ha_linksys_routers.domain.errors import CannotConnectError
from tests.emulator.server import BASE, PRIMARY_SERIAL, Emulator

if TYPE_CHECKING:
    from pytest_homeassistant.common import MockConfigEntry

    from custom_components.ha_linksys_routers.coordinator import LinksysCoordinator

AUDIT = "custom_components.ha_linksys_routers.audit"
UPNP = f"{BASE}routerupnp/RouterUPnP2"
DFS = f"{BASE}wirelessap/DynamicFrequencySelection"
CHECK = "button.living_room_check_for_firmware_update"
INSTALL = "button.living_room_install_firmware_update"
UPNP_SWITCH = "switch.living_room_upnp"
DFS_SWITCH = "switch.living_room_dfs_channels"


def _types(events: list[Event]) -> list[str]:
    return [e.data["type"] for e in events]


async def _setup(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    emulator: Emulator,
    *,
    upnp: bool | None = True,
    dfs: bool | None = True,
    allow_install: bool = False,
) -> LinksysCoordinator:
    emulator.services += [UPNP, DFS]
    emulator.upnp_enabled = upnp
    emulator.dfs_supported = dfs
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, options={OPT_ALLOW_FIRMWARE_INSTALL: allow_install}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


async def _users(hass: HomeAssistant) -> tuple[str, str]:
    admin = await hass.auth.async_create_user("boss", group_ids=[GROUP_ID_ADMIN])
    guest = await hass.auth.async_create_user("kid", group_ids=[GROUP_ID_USER])
    return admin.id, guest.id


async def _press(hass: HomeAssistant, entity: str, context: Context | None = None):
    await hass.services.async_call(
        "button", "press", {"entity_id": entity}, blocking=True, context=context
    )


async def _switch(hass: HomeAssistant, entity: str, on: bool, **kwargs) -> None:  # type: ignore[no-untyped-def]
    await hass.services.async_call(
        "switch",
        "turn_on" if on else "turn_off",
        {"entity_id": entity},
        blocking=True,
        **kwargs,
    )
    await hass.async_block_till_done()


# --- firmware check and install buttons --------------------------------------


async def test_check_button_asks_the_router_and_reports_the_result(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """The check never installs, and its result is an event and a sensor."""
    emulator.firmware = [
        {"deviceUUID": "node-2", "lastSuccessfulCheckTime": "2026-12-01T00:00:00Z"}
    ]
    await _setup(hass, mock_entry, emulator)
    events = async_capture_events(hass, EVENT_BUS_NAME)
    emulator.firmware_check_stamp = "2026-12-14T00:00:00Z"
    await _press(hass, CHECK)
    await hass.async_block_till_done()
    assert emulator.firmware_checks == 1
    assert emulator.firmware_installs == []
    assert _types(events) == ["firmware_check_requested", "firmware_check_completed"]
    done = events[1].data
    assert done["update_available"] is False
    assert "device_id" in done
    checked = hass.states.get("sensor.bedroom_firmware_last_checked")
    assert checked.state.startswith("2026-12-14T00:00:00")


async def test_check_reports_the_offered_version(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A check that finds a release names it in the event."""
    emulator.firmware = [
        {
            "deviceUUID": "node-2",
            "lastSuccessfulCheckTime": "2026-12-01T00:00:00Z",
            "availableUpdate": {"firmwareVersion": "1.1.9"},
        }
    ]
    await _setup(hass, mock_entry, emulator)
    events = async_capture_events(hass, EVENT_BUS_NAME)
    emulator.firmware_check_stamp = "2026-12-14T00:00:00Z"
    await _press(hass, CHECK)
    await hass.async_block_till_done()
    done = next(e for e in events if e.data["type"] == "firmware_check_completed")
    assert done.data["detail"] == "1.1.9"
    assert done.data["update_available"] is True


async def test_check_refused_while_an_install_runs(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A check during an install would only confuse the router."""
    emulator.firmware = [
        {"deviceUUID": "node-2", "pendingOperation": {"progressPercent": 10}}
    ]
    await _setup(hass, mock_entry, emulator)
    with pytest.raises(HomeAssistantError) as err:
        await _press(hass, CHECK)
    assert err.value.translation_key == "firmware_update_running"
    assert emulator.firmware_checks == 0


async def test_check_failure_is_translated(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """An unknown action reads as not supported."""
    await _setup(hass, mock_entry, emulator)
    emulator.unknown_actions.add(f"{BASE}nodes/firmwareupdate/UpdateFirmwareNow")
    with pytest.raises(HomeAssistantError) as err:
        await _press(hass, CHECK)
    assert err.value.translation_key == "not_supported"


async def test_install_button_needs_the_install_option(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """The install button follows the same opt-in as the update entity."""
    emulator.firmware = [
        {
            "deviceUUID": "node-2",
            "lastSuccessfulCheckTime": "2026-12-01T00:00:00Z",
            "availableUpdate": {"firmwareVersion": "1.1.9"},
        }
    ]
    await _setup(hass, mock_entry, emulator)
    with pytest.raises(HomeAssistantError) as err:
        await _press(hass, INSTALL)
    assert err.value.translation_key == "firmware_install_disabled"
    assert emulator.firmware_installs == []


async def test_install_button_installs_when_allowed(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """With installs allowed the button starts the update and reports it."""
    emulator.firmware = [
        {
            "deviceUUID": "node-2",
            "lastSuccessfulCheckTime": "2026-12-01T00:00:00Z",
            "availableUpdate": {"firmwareVersion": "1.1.9"},
        }
    ]
    await _setup(hass, mock_entry, emulator, allow_install=True)
    events = async_capture_events(hass, EVENT_BUS_NAME)
    await _press(hass, INSTALL)
    await hass.async_block_till_done()
    assert len(emulator.firmware_installs) == 1
    assert "firmware_update_requested" in _types(events)


@pytest.mark.parametrize("entity", [CHECK, INSTALL])
async def test_firmware_buttons_are_admin_only(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator, entity: str
) -> None:
    """A non-administrator cannot press them."""
    await _setup(hass, mock_entry, emulator, allow_install=True)
    _, guest = await _users(hass)
    with pytest.raises(Unauthorized):
        await _press(hass, entity, Context(user_id=guest))
    assert emulator.firmware_checks == 0
    assert emulator.firmware_installs == []


async def test_check_firmware_action(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """The action checks once per router and is administrator only."""
    await _setup(hass, mock_entry, emulator)
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, PRIMARY_SERIAL), mock_entry.entry_id
    )
    child = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, "12K10M22222222"), mock_entry.entry_id
    )
    admin, guest = await _users(hass)
    data = {"device_id": [device.id, child.id]}
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "check_firmware",
            data,
            blocking=True,
            context=Context(user_id=guest),
        )
    await hass.services.async_call(
        DOMAIN, "check_firmware", data, blocking=True, context=Context(user_id=admin)
    )
    assert emulator.firmware_checks == 1
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN, "check_firmware", {"device_id": ["nope"]}, blocking=True
        )


async def test_check_action_reports_a_failure(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A router that refuses the check fails the action."""
    await _setup(hass, mock_entry, emulator)
    emulator.unknown_actions.add(f"{BASE}nodes/firmwareupdate/UpdateFirmwareNow")
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, PRIMARY_SERIAL), mock_entry.entry_id
    )
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN, "check_firmware", {"device_id": [device.id]}, blocking=True
        )


# --- UPnP and DFS --------------------------------------------------------------


async def test_upnp_switch_writes_all_three_flags_and_reports(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """Turning UPnP off keeps the other flags and fires both events."""
    await _setup(hass, mock_entry, emulator)
    events = async_capture_events(hass, EVENT_BUS_NAME)
    assert hass.states.get(UPNP_SWITCH).state == "on"
    await _switch(hass, UPNP_SWITCH, False)
    assert emulator.upnp_writes == [
        {
            "isUPnPEnabled": False,
            "canUsersConfigure": True,
            "canUsersDisableWANAccess": False,
        }
    ]
    assert hass.states.get(UPNP_SWITCH).state == "off"
    assert _types(events) == ["setting_change_requested", "upnp_changed"]
    assert events[0].data["setting"] == "upnp"
    assert events[0].data["detail"] == "disabled"
    assert events[1].data["detail"] == "disabled"
    await _switch(hass, UPNP_SWITCH, True)
    assert hass.states.get(UPNP_SWITCH).state == "on"
    assert emulator.upnp_writes[-1]["isUPnPEnabled"] is True


async def test_dfs_switch_and_status_sensor(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """DFS shows a status sensor, switches, and reports the change."""
    await _setup(hass, mock_entry, emulator)
    events = async_capture_events(hass, EVENT_BUS_NAME)
    status = "sensor.living_room_dfs_status"
    assert hass.states.get(status).state == "disabled"
    assert hass.states.get(DFS_SWITCH).state == "off"
    await _switch(hass, DFS_SWITCH, True)
    assert emulator.dfs_writes == [True]
    assert hass.states.get(DFS_SWITCH).state == "on"
    assert hass.states.get(status).state == "enabled"
    assert _types(events) == ["setting_change_requested", "dfs_changed"]


async def test_dfs_not_supported_by_the_radio(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A router that has the action but no DFS shows the status, no switch."""
    await _setup(hass, mock_entry, emulator)
    emulator.dfs_supported = False
    coordinator = mock_entry.runtime_data
    coordinator._slow_at = None
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.living_room_dfs_status").state == "unsupported"


async def test_router_without_the_settings_has_no_switches(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """Nothing is offered that the router does not advertise."""
    await _setup(hass, mock_entry, emulator, upnp=None, dfs=None)
    assert hass.states.get(UPNP_SWITCH) is None
    assert hass.states.get(DFS_SWITCH) is None
    assert hass.states.get("sensor.living_room_dfs_status") is None
    coordinator = mock_entry.runtime_data
    for setting in ("upnp", "dfs", "bogus"):
        with pytest.raises(HomeAssistantError) as err:
            await coordinator.async_set_setting(setting, True)
        assert err.value.translation_key == "not_supported"


async def test_switches_are_admin_only(
    hass: HomeAssistant,
    mock_entry: MockConfigEntry,
    emulator: Emulator,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A non-administrator cannot change a router setting."""
    caplog.set_level(logging.INFO, logger=AUDIT)
    await _setup(hass, mock_entry, emulator)
    admin, guest = await _users(hass)
    with pytest.raises(Unauthorized):
        await _switch(hass, UPNP_SWITCH, False, context=Context(user_id=guest))
    assert emulator.upnp_writes == []
    assert "event=access outcome=denied" in caplog.text
    await _switch(hass, UPNP_SWITCH, False, context=Context(user_id=admin))
    assert len(emulator.upnp_writes) == 1
    assert "event=set_upnp outcome=success" in caplog.text


async def test_a_refused_write_is_translated_and_audited(
    hass: HomeAssistant,
    mock_entry: MockConfigEntry,
    emulator: Emulator,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A router that rejects the change raises an error, never a silent no-op."""
    caplog.set_level(logging.INFO, logger=AUDIT)
    await _setup(hass, mock_entry, emulator)
    emulator.set_result = "ErrorInvalidInput"
    with pytest.raises(HomeAssistantError) as err:
        await _switch(hass, DFS_SWITCH, True)
    assert err.value.translation_key == "start_failed"
    assert "event=set_dfs outcome=failure" in caplog.text
    assert hass.states.get(DFS_SWITCH).state == "off"


async def test_upnp_without_its_other_flags_is_not_guessed(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """When the router hides a flag the integration will not invent one."""
    await _setup(hass, mock_entry, emulator)
    del emulator.upnp_flags["canUsersConfigure"]
    with pytest.raises(HomeAssistantError) as err:
        await _switch(hass, UPNP_SWITCH, False)
    assert err.value.translation_key == "not_supported"
    assert emulator.upnp_writes == []


async def test_a_change_made_elsewhere_is_reported(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """Flipping UPnP in the Linksys app fires the event on the next read."""
    coordinator = await _setup(hass, mock_entry, emulator)
    events = async_capture_events(hass, EVENT_BUS_NAME)
    emulator.upnp_enabled = False
    coordinator._slow_at = None
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _types(events) == ["upnp_changed"]


async def test_switch_entities_are_config_entities(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """Switches are configuration, not main controls, on the device page."""
    await _setup(hass, mock_entry, emulator)
    entry = er.async_get(hass).async_get(UPNP_SWITCH)
    assert entry.entity_category.value == "config"


def test_dfs_status_states() -> None:
    """The status reads unknown until the router says what it supports."""
    from dataclasses import replace  # noqa: PLC0415

    from custom_components.ha_linksys_routers.domain.models import (  # noqa: PLC0415
        HubSettings,
    )
    from custom_components.ha_linksys_routers.sensor import (  # noqa: PLC0415
        _dfs_state,
        _firmware_checked,
    )
    from tests.application.test_events import node, snap  # noqa: PLC0415

    base = snap()
    assert _dfs_state(node("A"), base) is None
    for flags, expected in (
        ({}, None),
        ({"dfs_supported": False}, "unsupported"),
        ({"dfs_supported": True}, None),
        ({"dfs_supported": True, "dfs_enabled": True}, "enabled"),
        ({"dfs_supported": True, "dfs_enabled": False}, "disabled"),
    ):
        shot = replace(base, settings=HubSettings(**flags))
        assert _dfs_state(node("A"), shot) == expected
    assert _firmware_checked(node("A"), base) is None


async def test_slow_read_in_flight_during_a_switch_write_is_not_cached(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A settings read that started before a write must not bring the old value back."""
    coordinator = await _setup(hass, mock_entry, emulator)
    assert hass.states.get(UPNP_SWITCH).state == "on"
    real = coordinator.client.async_fetch_slow
    started = asyncio.Event()
    gate = asyncio.Event()
    calls = 0

    async def held_first_read(identity: Any) -> Any:
        nonlocal calls
        calls += 1
        result = await real(identity)  # reads UPnP on, before the write
        if calls == 1:
            started.set()
            await gate.wait()
        return result

    with patch.object(coordinator.client, "async_fetch_slow", held_first_read):
        coordinator._slow_at = None  # a slow read is due in this refresh
        first = hass.async_create_task(coordinator.async_refresh())
        await started.wait()
        # The write goes out at once; its own refresh waits for the first one.
        written = asyncio.Event()
        real_write = coordinator.client.async_set_upnp

        async def tracked_write(enabled: bool) -> None:
            await real_write(enabled)
            written.set()

        with patch.object(coordinator.client, "async_set_upnp", tracked_write):
            write = hass.async_create_task(coordinator.async_set_setting("upnp", False))
            await written.wait()
        gate.set()
        await asyncio.wait_for(asyncio.gather(first, write), 10)
        await hass.async_block_till_done()
        assert emulator.upnp_enabled is False
        assert coordinator.data.settings.upnp_enabled is False
        await coordinator.async_refresh()  # served from the slow cache
        await hass.async_block_till_done()
    assert coordinator.data.settings.upnp_enabled is False
    assert hass.states.get(UPNP_SWITCH).state == "off"


async def test_silence_after_a_firmware_check_is_an_outage(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """Only a scan or speed check may hide a silent hub; a check may not."""
    coordinator = await _setup(hass, mock_entry, emulator)
    await _press(hass, CHECK)
    await hass.async_block_till_done()
    with patch.object(
        coordinator.client, "async_fetch_fast", side_effect=CannotConnectError
    ):
        await coordinator.async_refresh()
    assert coordinator.last_update_success is False


async def test_silence_after_a_setting_write_is_an_outage(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A UPnP or DFS write does not make the hub stop answering."""
    coordinator = await _setup(hass, mock_entry, emulator)
    await coordinator.async_set_setting("dfs", True)
    with patch.object(
        coordinator.client, "async_fetch_fast", side_effect=CannotConnectError
    ):
        await coordinator.async_refresh()
    assert coordinator.last_update_success is False


async def test_silence_during_a_scan_is_tolerated_until_a_reboot(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A scan keeps the last data; a reboot request ends that tolerance."""
    coordinator = await _setup(hass, mock_entry, emulator)
    await coordinator.async_start_channel_scan()
    with patch.object(
        coordinator.client, "async_fetch_fast", side_effect=CannotConnectError
    ):
        await coordinator.async_refresh()
        assert coordinator.last_update_success is True
    await coordinator.async_reboot_node(PRIMARY_SERIAL)
    with patch.object(
        coordinator.client, "async_fetch_fast", side_effect=CannotConnectError
    ):
        await coordinator.async_refresh()
    assert coordinator.last_update_success is False


async def test_install_reports_the_request_before_the_start(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """The refresh after an install reads it: requested, then started, at once."""
    emulator.firmware = [
        {
            "deviceUUID": "node-2",
            "lastSuccessfulCheckTime": "2026-12-01T00:00:00Z",
            "availableUpdate": {"firmwareVersion": "1.1.9"},
        }
    ]
    coordinator = await _setup(hass, mock_entry, emulator, allow_install=True)
    events = async_capture_events(hass, EVENT_BUS_NAME)
    await _press(hass, INSTALL)
    await hass.async_block_till_done()
    assert _types(events) == ["firmware_update_requested", "firmware_update_started"]
    assert any(s.update_pending for s in coordinator.data.firmware.values())


async def test_refused_install_leaves_no_install_window(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A refused install does not keep the slow tier and fast polling busy."""
    emulator.firmware = [
        {"deviceUUID": "node-2", "availableUpdate": {"firmwareVersion": "1.1.9"}}
    ]
    coordinator = await _setup(hass, mock_entry, emulator, allow_install=True)
    emulator.firmware_install_result = "ErrorSomething"
    with pytest.raises(HomeAssistantError):
        await coordinator.async_update_firmware()
    assert coordinator._firmware_until == 0.0

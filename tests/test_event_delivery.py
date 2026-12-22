"""Events, Activity entries and automations must agree with the entity states."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.ha_linksys_routers.const import (
    EVENT_BUS_NAME,
    OPT_FAST_INTERVAL,
    OPT_TRACKED_CLIENTS,
)
from custom_components.ha_linksys_routers.coordinator import LinksysCoordinator
from custom_components.ha_linksys_routers.domain.errors import CannotConnectError
from custom_components.ha_linksys_routers.domain.models import NetworkMode
from tests.emulator.server import PRIMARY_SERIAL, Emulator, client_device

EVENT_ENTITY = "event.living_room_network_events"
FIRMWARE_ACTION = "http://linksys.com/jnap/nodes/firmwareupdate/GetFirmwareUpdateStatus"


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> LinksysCoordinator:
    if hass.config_entries.async_get_entry(entry.entry_id) is None:
        entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


def _types(events: list[Event]) -> list[str]:
    return [e.data["type"] for e in events]


async def _refresh(
    hass: HomeAssistant, coordinator: LinksysCoordinator, n: int = 1
) -> None:
    for _ in range(n):
        await coordinator.async_refresh()
        await hass.async_block_till_done()


async def _automate(hass: HomeAssistant, trigger: dict[str, Any]) -> list[Event]:
    """Run an automation on ``trigger``; each run is recorded as one event."""
    runs = async_capture_events(hass, "test_automation_ran")
    # Without the patch the example blueprints are copied into the repository.
    with patch(
        "homeassistant.components.blueprint.models.DomainBlueprints.async_populate"
    ):
        assert await async_setup_component(
            hass,
            AUTOMATION_DOMAIN,
            {
                AUTOMATION_DOMAIN: {
                    "alias": "Test",
                    "triggers": [trigger],
                    "actions": [{"event": "test_automation_ran"}],
                }
            },
        )
    await hass.async_block_till_done()
    return runs


async def test_entity_states_are_current_when_an_event_fires(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A bus listener reads the entity state that the event announces."""
    coordinator = await _setup(hass, mock_entry)
    seen: list[str] = []

    @callback
    def _record(_event: Event) -> None:
        seen.append(
            hass.states.get("binary_sensor.living_room_speed_check_running").state
        )

    hass.bus.async_listen(EVENT_BUS_NAME, _record)
    emulator.speed_running = True
    await _refresh(hass, coordinator)
    assert seen == ["on"]


async def test_event_received_trigger_runs_after_an_outage(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """The restart found by the first refresh after an outage starts automations.

    Home Assistant ignores a change from unavailable, so the entity must be
    available again before the event is written to it.
    """
    coordinator = await _setup(hass, mock_entry)
    emulator.speed_running = True
    await _refresh(hass, coordinator)  # the entity holds an earlier event
    runs = await _automate(
        hass,
        {
            "trigger": "event.received",
            "target": {"entity_id": EVENT_ENTITY},
            "options": {"event_type": ["node_rebooted"]},
        },
    )
    coordinator._tolerate_until = 0.0
    emulator.fail_next = ["500"]
    await _refresh(hass, coordinator)
    assert hass.states.get(EVENT_ENTITY).state == "unavailable"
    emulator.uptime_seconds = 10
    await _refresh(hass, coordinator)
    assert len(runs) == 1


async def test_mode_change_reaches_the_event_entity(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """The reload after a mode change must not swallow the event."""
    coordinator = await _setup(hass, mock_entry)
    emulator.wan_type = "Bridge"
    await _refresh(hass, coordinator, 2)
    state = hass.states.get(EVENT_ENTITY)
    assert state.attributes["event_type"] == "mode_changed"
    assert state.attributes["detail"] == "bridge"


async def test_removed_node_is_named(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """The removal names the node, although its device is already gone."""
    events = async_capture_events(hass, EVENT_BUS_NAME)
    coordinator = await _setup(hass, mock_entry)
    coordinator._detector._absent_seconds = 0
    emulator.devices = [d for d in emulator.devices if d["deviceID"] != "node-3"]
    await _refresh(hass, coordinator, 3)
    assert events[-1].data["type"] == "node_removed"
    assert events[-1].data["node_name"] == "Office"


@pytest.mark.parametrize(
    ("start", "requested"),
    [
        ("async_start_speed_test", "speed_test_requested"),
        ("async_start_channel_scan", "channel_scan_requested"),
    ],
)
async def test_started_runs_record_who_asked(
    hass: HomeAssistant, mock_entry: MockConfigEntry, start: str, requested: str
) -> None:
    """A run started here is recorded with its user, before the start itself."""
    events = async_capture_events(hass, EVENT_BUS_NAME)
    coordinator = await _setup(hass, mock_entry)
    await getattr(coordinator, start)(Context(user_id="abc"))
    await hass.async_block_till_done()
    assert _types(events) == [requested, requested.replace("requested", "started")]
    assert events[0].context.user_id == "abc"


async def test_failed_firmware_read_keeps_the_last_status(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """One refused firmware read neither hides an update nor announces it again."""
    emulator.firmware = [
        {"deviceUUID": "node-2", "availableUpdate": {"firmwareVersion": "9.9.9"}}
    ]
    coordinator = await _setup(hass, mock_entry)
    events = async_capture_events(hass, EVENT_BUS_NAME)
    emulator.unknown_actions.add(FIRMWARE_ACTION)
    coordinator._slow_at = None
    await _refresh(hass, coordinator)
    assert hass.states.get("update.bedroom_firmware").state == "on"
    emulator.unknown_actions.clear()
    coordinator._slow_at = None
    await _refresh(hass, coordinator)
    assert events == []


async def test_reboot_is_followed_quickly(
    hass: HomeAssistant,
    mock_entry: MockConfigEntry,
    emulator: Emulator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """After a reboot request the refresh runs fast, without back-off."""
    coordinator = await _setup(hass, mock_entry)
    await coordinator.async_reboot_node(PRIMARY_SERIAL)
    assert coordinator.update_interval.total_seconds() == 5
    emulator.calls.clear()
    freezer.tick(6)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert emulator.calls  # the pending 60 s timer was replaced
    with patch.object(
        coordinator.client, "async_fetch_fast", side_effect=CannotConnectError
    ):
        await _refresh(hass, coordinator, 3)
    assert coordinator.update_interval.total_seconds() == 5


async def test_consider_home_counts_from_the_departure(
    hass: HomeAssistant,
    mock_entry: MockConfigEntry,
    emulator: Emulator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A client that was home for hours without other changes gets its window."""
    mock_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_entry,
        options={
            OPT_TRACKED_CLIENTS: ["aa:bb:cc:00:00:01"],
            "consider_home": 60,
            OPT_FAST_INTERVAL: 600,
        },
    )
    coordinator = await _setup(hass, mock_entry)
    freezer.tick(300)  # nothing changed, so no listener ran
    emulator.devices[3]["connections"] = []
    await _refresh(hass, coordinator)
    assert hass.states.get("device_tracker.client_1").state == "home"
    freezer.tick(61)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("device_tracker.client_1").state == "not_home"


async def test_client_events_survive_an_unknown_mode(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """One failed WAN read does not forget which clients were connected."""
    mock_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(mock_entry, options={"client_events": True})
    events = async_capture_events(hass, EVENT_BUS_NAME)
    coordinator = await _setup(hass, mock_entry)
    wan = "http://linksys.com/jnap/router/GetWANStatus"
    emulator.unknown_actions.add(wan)
    await _refresh(hass, coordinator)
    assert coordinator.data.mode is NetworkMode.UNKNOWN
    emulator.unknown_actions.clear()
    emulator.devices.append(client_device(9, "node-1"))
    await _refresh(hass, coordinator, 2)
    assert _types(events) == ["client_joined"]

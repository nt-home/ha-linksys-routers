"""Activity (logbook) tests: the device Activity card must show mesh events."""

from __future__ import annotations

import itertools
import json
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.components.recorder import Recorder
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

import custom_components.ha_linksys_routers as integration
from custom_components.ha_linksys_routers.application.events import EventType
from custom_components.ha_linksys_routers.const import DOMAIN, EVENT_BUS_NAME
from custom_components.ha_linksys_routers.coordinator import LinksysCoordinator
from custom_components.ha_linksys_routers.logbook import MAX_TEXT, describe
from tests.emulator.server import PRIMARY_SERIAL, Emulator, node_device

if TYPE_CHECKING:
    from pytest_homeassistant.typing import ClientSessionGenerator

_IDS = itertools.count(1)
CHILD_SERIAL = "12K10M22222222"
OFFICE_SERIAL = "12K10M33333333"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations() -> None:
    """Override the shared fixture: the recorder must be created before ``hass``.

    Each test requests ``recorder_mock`` first and ``enable_custom_integrations``
    right after it.
    """


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> LinksysCoordinator:
    # The frontend package is not needed to read Activity data, so the panel
    # registration is the only part of that dependency that is stubbed out.
    hass.config.components.add("frontend")
    with patch("homeassistant.components.frontend.async_register_built_in_panel"):
        assert await async_setup_component(hass, "logbook", {})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


async def _refresh(
    hass: HomeAssistant, coordinator: LinksysCoordinator, n: int = 1
) -> None:
    for _ in range(n):
        await coordinator.async_refresh()
        await hass.async_block_till_done()


async def _entries(
    hass: HomeAssistant,
    ws_client: Any,
    entry: MockConfigEntry,
    serial: str,
) -> list[dict[str, Any]]:
    """Read the Activity card for one device through the real websocket API."""
    await async_wait_recording_done(hass)
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, serial), entry.entry_id
    )
    assert device is not None
    now = dt_util.utcnow()
    await ws_client.send_json(
        {
            "id": next(_IDS),
            "type": "logbook/get_events",
            "start_time": (now - timedelta(hours=1)).isoformat(),
            "end_time": (now + timedelta(hours=1)).isoformat(),
            "device_ids": [device.id],
        }
    )
    response = await ws_client.receive_json()
    assert response["success"]
    return list(response["result"])


def _messages(rows: list[dict[str, Any]]) -> list[str]:
    return [f"{r['name']} {r['message']}" for r in rows if r.get("domain") == DOMAIN]


async def test_hub_activity_lists_wan_events(
    recorder_mock: Recorder,
    enable_custom_integrations: None,
    hass: HomeAssistant,
    hass_ws_client: ClientSessionGenerator,
    mock_entry: MockConfigEntry,
    emulator: Emulator,
) -> None:
    """A WAN outage and recovery appear in the hub's Activity card."""
    coordinator = await _setup(hass, mock_entry)
    ws_client = await hass_ws_client(hass)
    emulator.wan_status = "Disconnected"
    await _refresh(hass, coordinator, 2)
    emulator.wan_status = "Connected"
    await _refresh(hass, coordinator, 2)
    messages = _messages(await _entries(hass, ws_client, mock_entry, PRIMARY_SERIAL))
    assert "Linksys Routers Internet connection lost" in messages
    assert "Linksys Routers Internet connection restored" in messages


async def test_child_activity_lists_its_own_events(
    recorder_mock: Recorder,
    enable_custom_integrations: None,
    hass: HomeAssistant,
    hass_ws_client: ClientSessionGenerator,
    mock_entry: MockConfigEntry,
    emulator: Emulator,
) -> None:
    """Node events land on the node's own device, not only on the hub."""
    coordinator = await _setup(hass, mock_entry)
    ws_client = await hass_ws_client(hass)
    office = emulator.devices[2]
    saved = office["connections"]
    office["connections"] = []
    await _refresh(hass, coordinator, 2)
    office["connections"] = saved
    await _refresh(hass, coordinator, 2)
    child = _messages(await _entries(hass, ws_client, mock_entry, OFFICE_SERIAL))
    assert child == ["Office Went offline", "Office Came back online"]
    hub = _messages(await _entries(hass, ws_client, mock_entry, PRIMARY_SERIAL))
    assert not any(m.startswith("Office") for m in hub)


async def test_added_node_is_listed(
    recorder_mock: Recorder,
    enable_custom_integrations: None,
    hass: HomeAssistant,
    hass_ws_client: ClientSessionGenerator,
    mock_entry: MockConfigEntry,
    emulator: Emulator,
) -> None:
    """A node that joins later shows a node-added entry on its own device."""
    coordinator = await _setup(hass, mock_entry)
    ws_client = await hass_ws_client(hass)
    emulator.devices.append(
        node_device("node-4", "12K10M44444444", "Slave", "Garage", parent="node-1")
    )
    await _refresh(hass, coordinator)
    rows = await _entries(hass, ws_client, mock_entry, "12K10M44444444")
    assert _messages(rows) == ["Garage Joined the mesh"]


async def test_rebooting_node_keeps_its_device_and_its_activity(
    recorder_mock: Recorder,
    enable_custom_integrations: None,
    hass: HomeAssistant,
    hass_ws_client: ClientSessionGenerator,
    mock_entry: MockConfigEntry,
    emulator: Emulator,
) -> None:
    """A node away for many fast refreshes is not removed, so its log survives.

    A rebooting node drops out of the device list. Removing it after a few
    refreshes deleted its device, and with it every Activity entry it had.
    """
    coordinator = await _setup(hass, mock_entry)
    ws_client = await hass_ws_client(hass)
    registry = dr.async_get(hass)
    before = registry.async_get_device_by_identifier(
        (DOMAIN, OFFICE_SERIAL), mock_entry.entry_id
    )
    await coordinator.async_reboot_node(OFFICE_SERIAL)
    office = emulator.devices[2]
    emulator.devices.remove(office)
    await _refresh(hass, coordinator, 12)  # a 5 s poll for a minute
    emulator.devices.insert(2, office)
    await _refresh(hass, coordinator, 2)
    after = registry.async_get_device_by_identifier(
        (DOMAIN, OFFICE_SERIAL), mock_entry.entry_id
    )
    assert after is not None and after.id == before.id
    assert _messages(await _entries(hass, ws_client, mock_entry, OFFICE_SERIAL)) == [
        "Office Restart requested",
        "Office Went offline",
        "Office Came back online",
    ]


async def test_hub_restart_is_logged_when_the_hub_returns(
    recorder_mock: Recorder,
    enable_custom_integrations: None,
    hass: HomeAssistant,
    hass_ws_client: ClientSessionGenerator,
    mock_entry: MockConfigEntry,
    emulator: Emulator,
) -> None:
    """The hub's own restart shows up at once, not up to a slow interval later."""
    coordinator = await _setup(hass, mock_entry)
    ws_client = await hass_ws_client(hass)
    await coordinator.async_reboot_node(PRIMARY_SERIAL)
    emulator.status_override = 503
    await _refresh(hass, coordinator, 3)
    emulator.status_override = None
    emulator.uptime_seconds = 20
    await _refresh(hass, coordinator)  # the first refresh after the outage
    assert _messages(await _entries(hass, ws_client, mock_entry, PRIMARY_SERIAL)) == [
        "Living Room Restart requested",
        "Living Room Restarted",
    ]


@pytest.mark.parametrize("serial", [PRIMARY_SERIAL, CHILD_SERIAL])
async def test_reboot_request_is_audited(
    recorder_mock: Recorder,
    enable_custom_integrations: None,
    hass: HomeAssistant,
    hass_ws_client: ClientSessionGenerator,
    mock_entry: MockConfigEntry,
    serial: str,
) -> None:
    """A reboot request is recorded on the device that was asked to restart."""
    coordinator = await _setup(hass, mock_entry)
    ws_client = await hass_ws_client(hass)
    await coordinator.async_reboot_node(serial)
    await hass.async_block_till_done()
    messages = _messages(await _entries(hass, ws_client, mock_entry, serial))
    assert len(messages) == 1
    assert messages[0].endswith("Restart requested")


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"type": "wan_disconnected"}, "Linksys Routers Internet connection lost"),
        (
            {"type": "wan_ip_changed", "detail": "203.0.113.9"},
            "Linksys Routers WAN IP address changed",
        ),
        ({"type": "node_offline", "node_name": "Den"}, "Den Went offline"),
        ({"type": "node_removed", "node_serial": "SER1"}, "SER1 Left the mesh"),
        (
            {"type": "mode_changed", "detail": "bridge"},
            "Linksys Routers Operating mode changed to bridge",
        ),
        (
            {"type": "firmware_update_available", "node_name": "Den", "detail": "2.0"},
            "Den Firmware 2.0 available",
        ),
        (
            {"type": "node_firmware_updated", "node_name": "Den", "detail": "2.0"},
            "Den Updated to firmware 2.0",
        ),
        (
            {
                "type": "node_backhaul_changed",
                "node_name": "Den",
                "parent_name": "Hall",
            },
            "Den Connection to the mesh changed (now through Hall)",
        ),
        (
            {"type": "node_backhaul_changed", "node_name": "Den"},
            "Den Connection to the mesh changed",
        ),
        (
            {
                "type": "client_joined",
                "node_name": "Den",
                "client_name": "Phone",
                "client_mac": "AA",
            },
            "Den Phone connected",
        ),
        ({"type": "client_left", "node_name": "Den"}, "Den A client disconnected"),
        (
            {
                "type": "speed_test_completed",
                "download_mbps": 94.5,
                "upload_mbps": 11,
                "latency_ms": 7.2,
            },
            (
                "Linksys Routers Speed check completed: "
                "94.5 Mbit/s down, 11 Mbit/s up, 7.2 ms latency"
            ),
        ),
        ({"type": "speed_test_completed"}, "Linksys Routers Speed check completed"),
        (
            {"type": "speed_test_failed", "detail": "Timeout"},
            "Linksys Routers Speed check failed (Timeout)",
        ),
        ({"type": "speed_test_failed"}, "Linksys Routers Speed check failed"),
        (
            {"type": "authentication_failed"},
            "Linksys Routers Sign-in to the router failed",
        ),
        ({"type": "channel_scan_started"}, "Linksys Routers Channel scan started"),
        (
            {"type": "firmware_update_requested"},
            "Linksys Routers Firmware update requested",
        ),
        (
            {"type": "firmware_update_started", "node_name": "Den", "detail": "2.0"},
            "Den Firmware update to 2.0 started",
        ),
        (
            {"type": "firmware_update_started", "node_name": "Den"},
            "Den Firmware update started",
        ),
        (
            {"type": "firmware_check_requested"},
            "Linksys Routers Firmware check requested",
        ),
        (
            {"type": "firmware_check_completed", "detail": "2.0"},
            "Linksys Routers Firmware check completed: firmware 2.0 available",
        ),
        (
            {"type": "firmware_check_completed"},
            "Linksys Routers Firmware check completed: up to date",
        ),
        (
            {"type": "upnp_changed", "detail": "disabled"},
            "Linksys Routers UPnP disabled",
        ),
        ({"type": "dfs_changed", "detail": "enabled"}, "Linksys Routers DFS enabled"),
        (
            {"type": "guest_wifi_changed", "detail": "enabled"},
            "Linksys Routers Guest Wi-Fi enabled",
        ),
        (
            {"type": "setting_change_requested", "setting": "dfs", "detail": "enabled"},
            "Linksys Routers DFS change requested (enabled)",
        ),
        (
            {"type": "setting_change_requested", "detail": "enabled"},
            "Linksys Routers Setting change requested (enabled)",
        ),
        ({}, "Linksys Routers"),
        ({"type": "from_the_future"}, "Linksys Routers from_the_future"),
    ],
)
def test_describe_messages(data: dict[str, Any], expected: str) -> None:
    """Every event type reads as a short sentence and never fails."""
    row = describe(data)
    assert f"{row['name']} {row['message']}".strip() == expected


@pytest.mark.parametrize("kind", list(EventType))
def test_every_event_type_has_a_sentence_and_a_label(kind: EventType) -> None:
    """No event may reach the Activity card or the editor as a raw identifier."""
    assert describe({"type": kind.value})["message"] != kind.value
    strings = json.loads(
        (Path(integration.__file__).parent / "strings.json").read_text()
    )
    labels: dict[str, str] = {}
    for entity in strings["entity"]["event"].values():
        labels |= entity["state_attributes"]["event_type"]["state"]
    assert labels[kind.value]


def test_describe_cleans_hostile_router_text() -> None:
    """Control characters are dropped and long names are capped."""
    row = describe({"type": "node_online", "node_name": "Evil\n\x1b[31m" + "x" * 500})
    assert "\n" not in row["name"]
    assert "\x1b" not in row["name"]
    assert len(row["name"]) <= MAX_TEXT


async def test_event_context_user_is_kept_on_reboot_request(
    recorder_mock: Recorder,
    enable_custom_integrations: None,
    hass: HomeAssistant,
    mock_entry: MockConfigEntry,
) -> None:
    """The audit event carries the caller's context so the user is attributable."""
    coordinator = await _setup(hass, mock_entry)
    seen: list[Any] = []
    hass.bus.async_listen(EVENT_BUS_NAME, seen.append)
    context = Context(user_id="abc")
    await coordinator.async_reboot_node(CHILD_SERIAL, context)
    await hass.async_block_till_done()
    assert [e.data["type"] for e in seen] == ["node_reboot_requested"]
    assert seen[0].context.user_id == "abc"
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, CHILD_SERIAL), mock_entry.entry_id
    )
    assert seen[0].data["device_id"] == device.id

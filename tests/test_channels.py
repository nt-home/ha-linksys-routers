"""Wi-Fi channel sensors and the find_channels action."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from probatio import Invalid
from pytest_homeassistant.common import MockConfigEntry, async_capture_events

from custom_components.ha_linksys_routers.const import DOMAIN, EVENT_BUS_NAME
from custom_components.ha_linksys_routers.coordinator import LinksysCoordinator
from tests.emulator.server import (
    BASE,
    PRIMARY_SERIAL,
    Emulator,
    neighbor_scan,
    node_device,
    selected_channels,
)

OFFICE_SERIAL = "12K10M33333333"
BETTER = [
    selected_channels("node-1", 11, 149),
    selected_channels("node-2", 13, 44),
    selected_channels("node-3", 6, 100),
]
LOW = "sensor.living_room_mesh_channel_2_4_ghz"
OFFICE_LOW = "sensor.office_mesh_channel_2_4_ghz"
OFFICE_HIGH = "sensor.office_mesh_channel_5_ghz"
NEIGHBORS = "nodes/diagnostics/GetNodeNeighborInfo"
HIGH = "sensor.living_room_mesh_channel_5_ghz"


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir: str) -> str:
    """Use a temporary folder: the automation setup copies blueprints into it."""
    return hass_tmp_config_dir


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> LinksysCoordinator:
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


async def _until(condition: Any) -> None:
    for _ in range(300):
        if condition():
            return
        await asyncio.sleep(0.01)
    pytest.fail("the expected state was not reached")


def _device(hass: HomeAssistant, entry: MockConfigEntry, serial: str) -> str:
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, serial), entry.entry_id
    )
    assert device is not None
    return device.id


def _types(events: list[Any]) -> list[str]:
    return [e.data["type"] for e in events]


# sensors ----------------------------------------------------------------------


async def test_channel_sensors_show_the_number_of_each_radio(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """Every node has one sensor per radio whose state is the channel number."""
    await _setup(hass, mock_entry)
    states = {
        entity_id: hass.states.get(entity_id).state
        for node in ("living_room", "bedroom", "office")
        for band in ("2_4", "5")
        if (entity_id := f"sensor.{node}_mesh_channel_{band}_ghz")
    }
    assert list(states.values()) == ["13", "40", "13", "44", "2", "36"]
    assert hass.states.get(LOW).name == "Living Room Mesh channel 2.4 GHz"
    entry = er.async_get(hass).async_get(HIGH)
    assert entry is not None
    assert entry.unique_id == f"{PRIMARY_SERIAL}_wifi_channel_5ghz"
    assert "state_class" not in hass.states.get(HIGH).attributes


async def test_mr_router_channels(
    hass: HomeAssistant, mr_entry: MockConfigEntry
) -> None:
    """The MR7350's oddly named 5 GHz radio is a plain 5 GHz sensor."""
    await _setup(hass, mr_entry)
    assert (
        hass.states.get("sensor.dining_router_mesh_channel_2_4_ghz").state,
        hass.states.get("sensor.dining_router_mesh_channel_5_ghz").state,
    ) == ("10", "161")


async def test_second_radio_of_a_band_gets_its_own_sensor(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A tri-band node shows both of its 5 GHz radios."""
    emulator.channels[0]["channels"].append({"band": "5GHz", "channel": 149})
    await _setup(hass, mock_entry)
    assert hass.states.get(HIGH).state == "40"
    assert hass.states.get("sensor.living_room_mesh_channel_5_ghz_2").state == "149"


async def test_sensors_appear_when_channels_are_reported_later(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A setup during a scan creates the sensors once the scan is over."""
    emulator.scan_running = True
    coordinator = await _setup(hass, mock_entry)
    assert hass.states.get(HIGH) is None
    emulator.finish_scan()
    await _refresh(hass, coordinator, 2)
    assert hass.states.get(HIGH).state == "40"


async def test_node_left_out_by_the_router_shows_unknown_channels(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """An online node missing from the channel list has sensors, not a gap."""
    channels = list(emulator.channels)
    emulator.channels = [c for c in channels if c["deviceID"] != "node-3"]
    coordinator = await _setup(hass, mock_entry)
    office = [f"sensor.office_mesh_channel_{band}_ghz" for band in ("2_4", "5")]
    assert [hass.states.get(e).state for e in office] == ["unknown", "unknown"]
    assert hass.states.get("sensor.office_availability").state == "online"
    emulator.channels = channels
    await _refresh(hass, coordinator)
    assert [hass.states.get(e).state for e in office] == ["2", "36"]


def _leave_out_office(emulator: Emulator) -> None:
    """Reproduce the live fault: the router lists every node but one."""
    emulator.services.append(f"{BASE}nodes/diagnostics/Diagnostics2")
    emulator.channels = [c for c in emulator.channels if c["deviceID"] != "node-3"]
    emulator.neighbors = [
        neighbor_scan("node-1", ("00:11:22:33:44:33", 7), ("02:11:22:33:44:33", 44)),
        neighbor_scan("node-2", ("00:11:22:33:44:33", 7), ("00:11:22:33:44:78", 48)),
    ]


async def test_node_left_out_shows_the_channels_other_nodes_hear(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """The neighbour scan fills in for the router, also during a scan."""
    channels = list(emulator.channels)
    _leave_out_office(emulator)
    coordinator = await _setup(hass, mock_entry)
    assert hass.states.get(OFFICE_LOW).state == "7"
    assert hass.states.get(OFFICE_HIGH).state == "44"
    assert hass.states.get(HIGH).state == "40"
    emulator.scan_running = True
    await _refresh(hass, coordinator, 2)
    assert hass.states.get(OFFICE_HIGH).state == "44"
    # The router's own report wins as soon as there is one.
    emulator.finish_scan(channels)
    await _refresh(hass, coordinator)
    assert hass.states.get(OFFICE_LOW).state == "2"
    assert hass.states.get(OFFICE_HIGH).state == "36"


async def test_heard_channels_do_not_hold_up_a_channel_scan(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A waiting action ends although the neighbour scan lost the node."""
    _leave_out_office(emulator)
    coordinator = await _setup(hass, mock_entry)
    task = hass.async_create_background_task(
        coordinator.async_start_channel_scan(wait_timeout=60), "channel wait"
    )
    await _until(lambda: coordinator._waiting and emulator.scan_running)
    await coordinator.async_refresh()
    emulator.neighbors = []
    emulator.finish_scan()
    await _refresh(hass, coordinator, 2)
    await asyncio.wait_for(task, 5)
    assert hass.states.get(OFFICE_HIGH).state == "unknown"


async def test_neighbour_scan_is_read_only_when_a_node_is_left_out(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A complete channel list, or an offline node, costs no extra request."""
    emulator.services.append(f"{BASE}nodes/diagnostics/Diagnostics2")
    coordinator = await _setup(hass, mock_entry)
    office = next(d for d in emulator.devices if d["deviceID"] == "node-3")
    office["connections"] = []
    emulator.channels = [c for c in emulator.channels if c["deviceID"] != "node-3"]
    await _refresh(hass, coordinator)
    assert NEIGHBORS not in [c[0] for c in emulator.calls]


async def test_refused_neighbour_scan_leaves_the_channel_unknown(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """An unknown action is asked once and never breaks a refresh."""
    _leave_out_office(emulator)
    emulator.unknown_actions.add(f"{BASE}{NEIGHBORS}")
    coordinator = await _setup(hass, mock_entry)
    await _refresh(hass, coordinator, 2)
    assert coordinator.last_update_success
    assert hass.states.get(OFFICE_HIGH).state == "unknown"
    assert [c[0] for c in emulator.calls].count(NEIGHBORS) == 1


async def test_failing_neighbour_scan_is_asked_again(
    hass: HomeAssistant,
    mock_entry: MockConfigEntry,
    emulator: Emulator,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Any other error leaves the channel unknown until the next refresh."""
    _leave_out_office(emulator)
    answer = emulator._a_nodes_diagnostics_GetNodeNeighborInfo
    name = "_a_nodes_diagnostics_GetNodeNeighborInfo"
    monkeypatch.setattr(emulator, name, lambda: {"result": "ErrorBusy"})
    coordinator = await _setup(hass, mock_entry)
    assert coordinator.last_update_success
    assert hass.states.get(OFFICE_HIGH).state == "unknown"
    monkeypatch.setattr(emulator, name, answer)
    await _refresh(hass, coordinator)
    assert hass.states.get(OFFICE_HIGH).state == "44"


async def test_radio_left_out_by_the_router_shows_an_unknown_channel(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A radio on "automatic" (channel 0) has a sensor without a value."""
    emulator.channels[2] = selected_channels("node-3", 2, 0)
    await _setup(hass, mock_entry)
    assert hass.states.get("sensor.office_mesh_channel_2_4_ghz").state == "2"
    assert hass.states.get("sensor.office_mesh_channel_5_ghz").state == "unknown"


async def test_radios_of_another_model_are_not_assumed(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A node of another model, left out by the router, gets no made-up radio."""
    emulator.channels = [c for c in emulator.channels if c["deviceID"] != "node-3"]
    office = next(d for d in emulator.devices if d["deviceID"] == "node-3")
    office["model"]["modelNumber"] = "WHW03"
    await _setup(hass, mock_entry)
    assert hass.states.get("sensor.office_mesh_channel_5_ghz") is None


async def test_channels_are_kept_during_a_scan_and_unknown_when_gone(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A scan hides the channels for a while; an idle router without them does not."""
    coordinator = await _setup(hass, mock_entry)
    emulator.scan_running = True
    await _refresh(hass, coordinator, 2)
    assert hass.states.get(HIGH).state == "40"
    emulator.finish_scan([])
    await _refresh(hass, coordinator)
    assert hass.states.get(HIGH).state == "unknown"


async def test_returning_node_gets_its_channel_sensors_back(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A node removed from the mesh and added again has channel sensors again."""
    coordinator = await _setup(hass, mock_entry)
    coordinator._detector._absent_seconds = 0
    office = "sensor.office_mesh_channel_5_ghz"
    devices = list(emulator.devices)
    emulator.devices = [d for d in devices if d["deviceID"] != "node-3"]
    await _refresh(hass, coordinator, 3)
    assert hass.states.get(office) is None
    emulator.devices = [
        *emulator.devices,
        node_device("node-3", OFFICE_SERIAL, "Slave", "Office", parent="node-1"),
    ]
    await _refresh(hass, coordinator)
    assert hass.states.get(office).state == "36"


# action -----------------------------------------------------------------------


async def _call(hass: HomeAssistant, *devices: str, **data: Any) -> None:
    await hass.services.async_call(
        DOMAIN, "find_channels", {"device_id": list(devices), **data}, blocking=True
    )


async def test_action_without_wait_asks_each_router_once(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """Two nodes of one router start one scan, and the action returns at once."""
    coordinator = await _setup(hass, mock_entry)
    await _call(
        hass,
        _device(hass, mock_entry, PRIMARY_SERIAL),
        _device(hass, mock_entry, OFFICE_SERIAL),
    )
    assert emulator.scan_starts == 1
    assert emulator.scan_running
    assert coordinator._waiting == 0


async def test_action_waits_until_the_new_channels_are_in_use(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """The action ends with channels_selected, not when the scan stops."""
    events = async_capture_events(hass, EVENT_BUS_NAME)
    coordinator = await _setup(hass, mock_entry)
    device = _device(hass, mock_entry, PRIMARY_SERIAL)
    task = hass.async_create_background_task(
        _call(hass, device, wait_for_channels=True, timeout=60), "channel wait"
    )
    await _until(lambda: coordinator._waiting and emulator.scan_running)
    await coordinator.async_refresh()
    emulator.finish_scan(BETTER)
    await coordinator.async_refresh()
    await asyncio.sleep(0)
    assert _types(events)[-1] == "channel_scan_completed"
    assert not task.done()
    await coordinator.async_refresh()
    await asyncio.wait_for(task, 5)
    assert _types(events) == [
        "channel_scan_requested",
        "channel_scan_started",
        "channel_scan_completed",
        "channels_selected",
    ]
    done = events[-1].data
    assert done["detail"] == "Living Room 11, 149; Bedroom 13, 44; Office 6, 100"
    assert done["previous_channels"] == (
        "Living Room 13, 40; Bedroom 13, 44; Office 2, 36"
    )
    assert done["changed"] is True
    assert done["device_id"] == device
    assert hass.states.get(HIGH).state == "149"
    entity = hass.states.get("event.living_room_network_events")
    assert entity.attributes["event_type"] == "channels_selected"
    assert coordinator._waiting == 0
    assert not coordinator._waiters


async def test_action_wait_times_out(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """A selection that never ends fails with a clear error and cleans up."""
    coordinator = await _setup(hass, mock_entry)
    listeners = len(coordinator._event_listeners)
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_start_channel_scan(wait_timeout=0.05)
    assert err.value.translation_key == "channel_wait_timeout"
    assert coordinator._waiting == 0
    assert len(coordinator._event_listeners) == listeners


async def test_unload_ends_the_wait(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """Unloading the hub fails a waiting action at once."""
    coordinator = await _setup(hass, mock_entry)
    task = hass.async_create_background_task(
        coordinator.async_start_channel_scan(wait_timeout=60), "channel wait"
    )
    await _until(lambda: coordinator._waiting)
    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    with pytest.raises(HomeAssistantError) as err:
        await asyncio.wait_for(task, 5)
    assert err.value.translation_key == "no_hub"


async def test_action_refuses_a_second_scan(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A running scan is reported, never joined or restarted."""
    emulator.scan_running = True
    await _setup(hass, mock_entry)
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, _device(hass, mock_entry, PRIMARY_SERIAL))
    assert err.value.translation_key == "channel_scan_running"
    assert emulator.scan_starts == 0


async def test_action_validates_its_input(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """An unknown device and a timeout out of range start nothing."""
    await _setup(hass, mock_entry)
    with pytest.raises(ServiceValidationError):
        await _call(hass, "no-such-device")
    device = _device(hass, mock_entry, PRIMARY_SERIAL)
    for timeout in (59, 3601):
        with pytest.raises(Invalid):
            await _call(hass, device, wait_for_channels=True, timeout=timeout)
    assert emulator.scan_starts == 0


async def test_action_is_admin_only(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A signed-in user who is not an administrator is refused."""
    await _setup(hass, mock_entry)
    await hass.auth.async_create_user("owner", group_ids=[GROUP_ID_ADMIN])
    guest = await hass.auth.async_create_user("guest", group_ids=[GROUP_ID_USER])
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "find_channels",
            {"device_id": _device(hass, mock_entry, PRIMARY_SERIAL)},
            blocking=True,
            context=Context(user_id=guest.id),
        )
    assert emulator.scan_starts == 0


# automation, from trigger to next step -----------------------------------------


async def _automation(hass: HomeAssistant, device: str, **data: Any) -> list[Any]:
    """Set up "find channels, then a next step" and return the next-step events."""
    steps = async_capture_events(hass, "next_step")
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "alias": "Find channels",
                "triggers": {"trigger": "event", "event_type": "go"},
                "actions": [
                    {
                        "action": f"{DOMAIN}.find_channels",
                        "data": {"device_id": [device], **data},
                    },
                    {"event": "next_step"},
                ],
            }
        },
    )
    await hass.async_block_till_done()
    hass.bus.async_fire("go")
    return steps


async def test_automation_continues_after_the_channels_are_selected(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """With the wait on, the next step runs only after the switch."""
    coordinator = await _setup(hass, mock_entry)
    device = _device(hass, mock_entry, PRIMARY_SERIAL)
    steps = await _automation(hass, device, wait_for_channels=True, timeout=60)
    await _until(lambda: coordinator._waiting and emulator.scan_running)
    await coordinator.async_refresh()
    assert steps == []
    emulator.finish_scan(BETTER)
    await coordinator.async_refresh()
    await coordinator.async_refresh()
    await _until(lambda: steps)
    assert hass.states.get(LOW).state == "11"


async def test_automation_without_wait_continues_at_once(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """With the wait off, the next step runs while the router still scans."""
    await _setup(hass, mock_entry)
    steps = await _automation(hass, _device(hass, mock_entry, PRIMARY_SERIAL))
    await _until(lambda: steps)
    assert emulator.scan_running


async def test_automation_stops_when_the_wait_fails(
    hass: HomeAssistant,
    mock_entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A timeout stops the automation before its next step."""
    coordinator = await _setup(hass, mock_entry)
    start = coordinator.async_start_channel_scan
    ended = asyncio.Event()

    async def _short(context: Context, *, wait_timeout: float) -> None:
        assert wait_timeout == 60
        try:
            await start(context, wait_timeout=0.05)
        finally:
            ended.set()

    monkeypatch.setattr(coordinator, "async_start_channel_scan", _short)
    device = _device(hass, mock_entry, PRIMARY_SERIAL)
    steps = await _automation(hass, device, wait_for_channels=True, timeout=60)
    await asyncio.wait_for(ended.wait(), 5)
    await hass.async_block_till_done()
    assert steps == []
    assert hass.states.get("automation.find_channels").attributes["current"] == 0

"""Tests for the Internet status states, the node availability sensor and waiting."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.ha_linksys_routers.application.reboot import RebootWatch
from custom_components.ha_linksys_routers.const import (
    DOMAIN,
    REBOOT_OFFLINE_GRACE_SECONDS,
)
from custom_components.ha_linksys_routers.domain.errors import CannotConnectError
from tests.emulator.server import PRIMARY_SERIAL, Emulator
from tests.test_platforms import _refresh, _setup

OFFICE_SERIAL = "12K10M33333333"
STATUS = "sensor.living_room_availability"
OFFICE_STATUS = "sensor.office_availability"
WAN = "sensor.living_room_internet_status"


def test_reboot_watch_needs_offline_then_online() -> None:
    """A node counts as back once seen offline and online again."""
    watch = RebootWatch(0.0, 120.0)
    assert watch.observe(True, 5.0) is False
    assert watch.observe(False, 10.0) is False
    assert watch.observe(True, 20.0) is True


def test_reboot_watch_grace_for_unseen_offline() -> None:
    """A node never seen offline counts after the grace period."""
    watch = RebootWatch(0.0, 120.0)
    assert watch.observe(True, 119.0) is False
    assert watch.observe(True, 120.0) is True


async def test_internet_status_exposes_states(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """Internet status is an enum, so automations can pick its states."""
    coordinator = await _setup(hass, mock_entry)
    state = hass.states.get(WAN)
    assert state.state == "connected"
    assert state.attributes["device_class"] == "enum"
    assert state.attributes["options"] == [
        "connected",
        "connecting",
        "disconnected",
        "other",
    ]
    emulator.wan_status = "Disconnected"
    await _refresh(hass, coordinator)
    assert hass.states.get(WAN).state == "disconnected"
    emulator.wan_status = "SomethingNew"
    await _refresh(hass, coordinator)
    assert hass.states.get(WAN).state == "other"


async def test_availability_sensor(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """Every node has an online/offline sensor that follows the node."""
    coordinator = await _setup(hass, mock_entry)
    for entity_id in (STATUS, OFFICE_STATUS):
        state = hass.states.get(entity_id)
        assert state.state == "online"
        assert state.attributes["options"] == ["online", "offline"]
    office = emulator.devices[2]
    saved = office["connections"]
    office["connections"] = []
    await _refresh(hass, coordinator)
    assert hass.states.get(OFFICE_STATUS).state == "offline"
    assert hass.states.get(STATUS).state == "online"
    office["connections"] = saved
    await _refresh(hass, coordinator)
    assert hass.states.get(OFFICE_STATUS).state == "online"


async def test_availability_when_primary_unreachable(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """The primary node reads offline; children are unavailable until it returns."""
    coordinator = await _setup(hass, mock_entry)
    with patch.object(
        coordinator.client, "async_fetch_fast", side_effect=CannotConnectError
    ):
        await _refresh(hass, coordinator)
        assert hass.states.get(STATUS).state == "offline"
        assert hass.states.get(OFFICE_STATUS).state == "unavailable"
    await _refresh(hass, coordinator)
    assert hass.states.get(STATUS).state == "online"
    assert hass.states.get(OFFICE_STATUS).state == "online"


async def test_availability_sorts_first(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """The device page sorts by name, so Availability leads the sensors."""
    await _setup(hass, mock_entry)
    entities = er.async_entries_for_config_entry(
        er.async_get(hass), mock_entry.entry_id
    )
    by_device: dict[str, list[str]] = {}
    for e in entities:
        if (
            e.device_id
            and e.entity_category is None
            and e.domain in ("sensor", "binary_sensor")
        ):
            by_device.setdefault(e.device_id, []).append(str(e.original_name))
    assert by_device
    for names in by_device.values():
        assert sorted(names, key=str.casefold)[0] == "Availability"


async def _until_waiting(coordinator: object) -> None:
    """Let the reboot request finish so the wait has started."""
    for _ in range(200):
        if coordinator._waiting:  # type: ignore[attr-defined]
            return
        await asyncio.sleep(0.01)
    pytest.fail("the wait never started")


async def _drive_reboot(
    hass: HomeAssistant,
    coordinator: object,
    emulator: Emulator,
    task: asyncio.Task[None],
) -> None:
    """Take the office node away and bring it back while the call waits."""
    office = emulator.devices[2]
    saved = office["connections"]
    await _until_waiting(coordinator)
    assert not task.done()
    office["connections"] = []
    await coordinator.async_refresh()  # type: ignore[attr-defined]
    assert not task.done()
    office["connections"] = saved
    await coordinator.async_refresh()  # type: ignore[attr-defined]
    await asyncio.wait_for(task, 5)


async def test_reboot_action_waits_for_node_back(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """With wait_for_online the action returns only after offline then online."""
    coordinator = await _setup(hass, mock_entry)
    child = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, OFFICE_SERIAL), mock_entry.entry_id
    )
    task = hass.async_create_background_task(
        hass.services.async_call(
            DOMAIN,
            "reboot_node",
            {"device_id": child.id, "wait_for_online": True, "timeout": 60},
            blocking=True,
        ),
        "reboot wait",
    )
    await _drive_reboot(hass, coordinator, emulator, task)
    assert emulator.reboots == [{"action": "core/Reboot2"}]
    assert coordinator._waiting == 0
    assert coordinator._active_until == 0.0


async def test_reboot_wait_times_out(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """A node that never returns makes the wait fail with a clear error."""
    coordinator = await _setup(hass, mock_entry)
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_reboot_node(OFFICE_SERIAL, wait_timeout=0.05)
    assert err.value.translation_key == "reboot_wait_timeout"
    assert coordinator._waiting == 0


async def test_reboot_wait_grace_without_offline(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """A node never seen offline counts once the grace period has passed."""
    coordinator = await _setup(hass, mock_entry)
    with patch(
        "custom_components.ha_linksys_routers.coordinator.REBOOT_OFFLINE_GRACE_SECONDS",
        0,
    ):
        task = hass.async_create_background_task(
            coordinator.async_reboot_node(OFFICE_SERIAL, wait_timeout=30),
            "reboot wait",
        )
        # The grace timer decides: no refresh (and no changed data) is needed.
        await asyncio.wait_for(task, 5)


async def test_reboot_wait_grace_needs_no_new_data(
    hass: HomeAssistant, mock_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """With unchanged data the coordinator notifies nobody; the grace timer does."""
    coordinator = await _setup(hass, mock_entry)
    task = hass.async_create_background_task(
        coordinator.async_reboot_node(OFFICE_SERIAL, wait_timeout=600),
        "reboot wait",
    )
    # The frozen clock stops timed sleeps: yield to the loop instead.
    for _ in range(100_000):
        if coordinator._waiting:
            break
        await asyncio.sleep(0)
    assert coordinator._waiting
    await _refresh(hass, coordinator)  # same snapshot: no listener runs
    assert not task.done()
    freezer.tick(REBOOT_OFFLINE_GRACE_SECONDS + 1)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    for _ in range(1000):
        if task.done():
            break
        await asyncio.sleep(0)
    done = task.done()
    task.cancel()
    assert done
    assert task.exception() is None
    assert coordinator._waiting == 0


async def test_unload_ends_a_pending_wait(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """A reload does not leave a reboot wait hanging until its timeout."""
    coordinator = await _setup(hass, mock_entry)
    task = hass.async_create_background_task(
        coordinator.async_reboot_node(OFFICE_SERIAL, wait_timeout=1800),
        "reboot wait",
    )
    await _until_waiting(coordinator)
    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    with pytest.raises(HomeAssistantError) as err:
        await asyncio.wait_for(task, 5)
    assert err.value.translation_key == "no_hub"
    assert coordinator._waiters == set()


async def test_reboot_wait_keeps_other_fast_poll_windows(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """The end of a wait does not cut short the window another action set."""
    coordinator = await _setup(hass, mock_entry)
    with patch(
        "custom_components.ha_linksys_routers.coordinator.REBOOT_OFFLINE_GRACE_SECONDS",
        0,
    ):
        task = hass.async_create_background_task(
            coordinator.async_reboot_node(OFFICE_SERIAL, wait_timeout=30),
            "reboot wait",
        )
        coordinator._active_until = 10**12  # a scan started meanwhile
        await asyncio.wait_for(task, 5)
    assert coordinator._active_until == 10**12


async def test_reboot_without_reboot2_is_not_supported(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A firmware without Reboot2 reports not supported; no other host is tried."""
    coordinator = await _setup(hass, mock_entry)
    emulator.unknown_actions.add("http://linksys.com/jnap/core/Reboot2")
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_reboot_node(OFFICE_SERIAL)
    assert err.value.translation_key == "not_supported"
    assert emulator.reboots == []


@pytest.mark.parametrize("service", ["core/Core7", "core/Core8"])
async def test_child_reboot_needs_the_core8_service(
    hass: HomeAssistant,
    mock_entry: MockConfigEntry,
    emulator: Emulator,
    service: str,
) -> None:
    """A hub without Core8 (an MX2000) has a reboot button for itself only."""
    supported = service == "core/Core8"
    registry = er.async_get(hass)
    mock_entry.add_to_hass(hass)
    old = registry.async_get_or_create(
        "button", DOMAIN, f"{OFFICE_SERIAL}_reboot", config_entry=mock_entry
    )
    emulator.services = [f"http://linksys.com/jnap/{service}"]
    coordinator = await _setup(hass, mock_entry)
    assert (registry.async_get(old.entity_id) is not None) is supported
    hub = f"{PRIMARY_SERIAL}_reboot"
    assert registry.async_get_entity_id("button", DOMAIN, hub) is not None
    if supported:
        await coordinator.async_reboot_node(OFFICE_SERIAL)
        assert emulator.reboots == [{"action": "core/Reboot2"}]
        return
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_reboot_node(OFFICE_SERIAL)
    assert err.value.translation_key == "child_reboot_not_supported"
    assert emulator.reboots == []
    assert OFFICE_SERIAL not in coordinator._reboot_at


async def test_reboot_refused_by_the_router_is_translated(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """Any other refusal reads as a failed reboot and can be retried at once."""
    coordinator = await _setup(hass, mock_entry)
    emulator.status_override = 404
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_reboot_node(OFFICE_SERIAL)
    assert err.value.translation_key == "reboot_failed"
    assert OFFICE_SERIAL not in coordinator._reboot_at


async def test_reboot_action_rejects_short_timeout(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """The timeout has a lower bound."""
    await _setup(hass, mock_entry)
    child = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, OFFICE_SERIAL), mock_entry.entry_id
    )
    with pytest.raises(Exception, match="timeout|value must be"):
        await hass.services.async_call(
            DOMAIN,
            "reboot_node",
            {"device_id": child.id, "wait_for_online": True, "timeout": 1},
            blocking=True,
        )


async def test_primary_reboot_wait_no_backoff(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """While waiting, failed refreshes keep the fast cadence instead of backing off."""
    coordinator = await _setup(hass, mock_entry)
    task = hass.async_create_background_task(
        coordinator.async_reboot_node(PRIMARY_SERIAL, wait_timeout=30),
        "reboot wait",
    )
    await _until_waiting(coordinator)
    with patch.object(
        coordinator.client, "async_fetch_fast", side_effect=CannotConnectError
    ):
        await _refresh(hass, coordinator, 3)
    assert coordinator.update_interval.total_seconds() <= 5
    await _refresh(hass, coordinator)
    await asyncio.wait_for(task, 5)

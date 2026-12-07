"""Tests for the Internet status states, the node availability sensor and waiting."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ha_linksys_routers.application.reboot import RebootWatch
from custom_components.ha_linksys_routers.const import DOMAIN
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
        await _until_waiting(coordinator)
        await _refresh(hass, coordinator)
        await asyncio.wait_for(task, 5)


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

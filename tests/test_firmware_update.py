"""Firmware install: action, update entity, options and progress events."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import MappingProxyType
from typing import TYPE_CHECKING

import pytest
from homeassistant.components.update import UpdateEntityFeature
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import device_registry as dr

from custom_components.ha_linksys_routers.application.events import (
    EventDetector,
    EventType,
)
from custom_components.ha_linksys_routers.const import (
    DOMAIN,
    EVENT_BUS_NAME,
    OPT_ALLOW_FIRMWARE_INSTALL,
)
from custom_components.ha_linksys_routers.domain.models import (
    FirmwareStatus,
    HubSnapshot,
)
from tests.application.test_events import child, feed, snap
from tests.emulator.server import PRIMARY_SERIAL, Emulator

if TYPE_CHECKING:
    from pytest_homeassistant.common import MockConfigEntry

    from custom_components.ha_linksys_routers.coordinator import LinksysCoordinator

OFFER = {"deviceUUID": "node-2", "availableUpdate": {"firmwareVersion": "1.1.8.999999"}}


def _capture(hass: HomeAssistant) -> list[Event]:
    events: list[Event] = []

    @callback
    def _record(event: Event) -> None:
        events.append(event)

    hass.bus.async_listen(EVENT_BUS_NAME, _record)
    return events


async def _setup(
    hass: HomeAssistant, entry: MockConfigEntry, *, allow: bool = True
) -> LinksysCoordinator:
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, options={OPT_ALLOW_FIRMWARE_INSTALL: allow}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


async def _offer(
    hass: HomeAssistant, coordinator: LinksysCoordinator, e: Emulator
) -> None:
    e.firmware = [dict(OFFER, deviceUUID=d["deviceID"]) for d in e.devices[:3]]
    coordinator._slow_at = None
    await coordinator.async_refresh()
    await hass.async_block_till_done()


def _device(hass: HomeAssistant, entry: MockConfigEntry) -> str:
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, PRIMARY_SERIAL), entry.entry_id
    )
    assert device is not None
    return device.id


async def test_install_is_off_by_default(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """Without the option the entity cannot install and the action refuses."""
    coordinator = await _setup(hass, mock_entry, allow=False)
    await _offer(hass, coordinator, emulator)
    state = hass.states.get("update.bedroom_firmware")
    assert state.attributes["supported_features"] == 0
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            DOMAIN,
            "update_firmware",
            {"device_id": _device(hass, mock_entry)},
            blocking=True,
        )
    assert err.value.translation_key == "firmware_install_disabled"
    assert emulator.firmware_installs == []


async def test_action_refuses_without_offer(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """Nothing to install is a clear error, not a router call."""
    coordinator = await _setup(hass, mock_entry)
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_update_firmware()
    assert err.value.translation_key == "no_firmware_update"
    assert emulator.firmware_installs == []


async def test_action_installs_and_reports_progress(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """The action installs once, shows progress, and a second call is refused."""
    events = _capture(hass)
    coordinator = await _setup(hass, mock_entry)
    await _offer(hass, coordinator, emulator)
    assert hass.states.get("update.bedroom_firmware").state == "on"
    await hass.services.async_call(
        DOMAIN,
        "update_firmware",
        {"device_id": _device(hass, mock_entry)},
        blocking=True,
    )
    await hass.async_block_till_done()
    await coordinator.async_refresh()
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert emulator.firmware_installs == [{"action": "UpdateFirmwareNow"}]
    types = [e.data["type"] for e in events]
    assert "firmware_update_requested" in types
    assert "firmware_update_started" in types
    state = hass.states.get("update.bedroom_firmware")
    assert state.attributes["in_progress"] is True
    assert state.attributes["update_percentage"] == 40
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_update_firmware()
    assert err.value.translation_key == "firmware_update_running"


async def test_action_wait_returns_when_done_and_ready(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """With waiting, the action ends only after the new version runs, then events."""
    events = _capture(hass)
    coordinator = await _setup(hass, mock_entry)
    await _offer(hass, coordinator, emulator)
    task = hass.async_create_background_task(
        hass.services.async_call(
            DOMAIN,
            "update_firmware",
            {
                "device_id": _device(hass, mock_entry),
                "wait_for_online": True,
                "timeout": 60,
            },
            blocking=True,
        ),
        "firmware wait",
    )
    for _ in range(200):
        if emulator.firmware_installs:
            break
        await asyncio.sleep(0.01)
    await coordinator.async_refresh()
    await coordinator.async_refresh()
    assert not task.done()
    emulator.finish_firmware()
    await coordinator.async_refresh()
    await coordinator.async_refresh()
    await asyncio.wait_for(task, 5)
    await hass.async_block_till_done()
    done = [e for e in events if e.data["type"] == "node_firmware_updated"]
    assert {e.data["detail"] for e in done} == {"1.1.8.999999"}
    assert hass.states.get("update.bedroom_firmware").state == "off"
    assert coordinator._firmware_until == 0.0


async def test_action_wait_times_out(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """An install that never ends fails the waiting action with a clear error."""
    coordinator = await _setup(hass, mock_entry)
    await _offer(hass, coordinator, emulator)
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_update_firmware(wait_timeout=0.05)
    assert err.value.translation_key == "firmware_wait_timeout"


async def test_router_refusal_is_translated(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """A router that rejects the install raises start_failed."""
    coordinator = await _setup(hass, mock_entry)
    await _offer(hass, coordinator, emulator)
    emulator.firmware_install_result = "_ErrorInvalidInput"
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_update_firmware()
    assert err.value.translation_key == "start_failed"


async def test_update_entity_installs(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """update.install on a node entity installs mesh-wide when allowed."""
    coordinator = await _setup(hass, mock_entry)
    await _offer(hass, coordinator, emulator)
    state = hass.states.get("update.bedroom_firmware")
    assert state.attributes["supported_features"] & UpdateEntityFeature.INSTALL
    await hass.services.async_call(
        "update", "install", {"entity_id": "update.bedroom_firmware"}, blocking=True
    )
    assert emulator.firmware_installs == [{"action": "UpdateFirmwareNow"}]


async def test_update_entity_install_needs_admin(
    hass: HomeAssistant,
    mock_entry: MockConfigEntry,
    emulator: Emulator,
    hass_read_only_user,
) -> None:
    """A non-administrator cannot install firmware."""
    from homeassistant.core import Context  # noqa: PLC0415

    coordinator = await _setup(hass, mock_entry)
    await _offer(hass, coordinator, emulator)
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            "update",
            "install",
            {"entity_id": "update.bedroom_firmware"},
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )
    assert emulator.firmware_installs == []


def _status(version: str | None, *, pending: bool = False) -> dict[str, FirmwareStatus]:
    return {"id-A": FirmwareStatus(version, pending, 10 if pending else None)}


def _snap(
    firmware: str,
    *,
    online: bool = True,
    status: dict[str, FirmwareStatus] | None = None,
) -> HubSnapshot:
    base = snap((child("A", firmware=firmware, online=online),))
    return replace(base, firmware=MappingProxyType(status or {}))


def test_detector_started_then_done_only_when_ready() -> None:
    """Started fires on the first pending read; done waits for online, no pending."""
    det = EventDetector()
    assert feed(det, _snap("1.0", status=_status("1.1"))) == []
    started = feed(det, _snap("1.0", status=_status("1.1", pending=True)))
    assert [e.type for e in started] == [EventType.FIRMWARE_UPDATE_STARTED]
    assert started[0].detail == "1.1"
    # Still pending, and the node is away: nothing yet.
    assert (
        feed(det, _snap("1.1", online=False, status=_status("1.1", pending=True))) == []
    )
    # New version seen but the install still reports pending: not ready.
    assert feed(det, _snap("1.1", status=_status("1.1", pending=True))) == []
    done = feed(det, _snap("1.1", status=_status(None)))
    assert [e.type for e in done] == [EventType.NODE_FIRMWARE_UPDATED]
    assert done[0].data == {"previous_version": "1.0"}
    assert feed(det, _snap("1.1", status=_status(None))) == []


def test_detector_pending_at_startup_is_not_replayed() -> None:
    """An install already running when the integration loads fires no start."""
    det = EventDetector()
    assert feed(det, _snap("1.0", status=_status("1.1", pending=True))) == []
    assert feed(det, _snap("1.0", status=_status("1.1", pending=True))) == []

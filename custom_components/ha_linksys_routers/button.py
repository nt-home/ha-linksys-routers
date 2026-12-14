"""Button platform: reboot, firmware check and update, Channel Finder, speed check."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity

from .domain.models import NodeRole
from .entity import LinksysEntity, async_add_node_entities

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity import Entity
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import LinksysConfigEntry, LinksysCoordinator
    from .domain.models import Node

PARALLEL_UPDATES = 1


class LinksysRebootButton(LinksysEntity, ButtonEntity):
    """Reboot one node."""

    _attr_device_class = ButtonDeviceClass.RESTART

    def __init__(self, coordinator: LinksysCoordinator, serial: str) -> None:
        """Create the button."""
        super().__init__(coordinator, serial, "reboot")

    async def async_press(self) -> None:
        """Reboot the node through the coordinator use case."""
        await self.async_require_admin()
        await self.coordinator.async_reboot_node(self._serial, self._context)


class LinksysFirmwareCheckButton(LinksysEntity, ButtonEntity):
    """Ask the router to look for new firmware (nothing is installed)."""

    def __init__(self, coordinator: LinksysCoordinator, serial: str) -> None:
        """Create the button."""
        super().__init__(coordinator, serial, "firmware_check")

    async def async_press(self) -> None:
        """Start the firmware check through the coordinator use case."""
        await self.async_require_admin()
        await self.coordinator.async_check_firmware(self._context)


class LinksysFirmwareUpdateButton(LinksysEntity, ButtonEntity):
    """Install the firmware the router offers, when installs are allowed."""

    def __init__(self, coordinator: LinksysCoordinator, serial: str) -> None:
        """Create the button."""
        super().__init__(coordinator, serial, "firmware_update")

    async def async_press(self) -> None:
        """Start the install through the coordinator use case."""
        await self.async_require_admin()
        await self.coordinator.async_update_firmware(self._context)


class LinksysChannelScanButton(LinksysEntity, ButtonEntity):
    """Start Channel Finder (scan Wi-Fi channels) on the mesh."""

    def __init__(self, coordinator: LinksysCoordinator, serial: str) -> None:
        """Create the button."""
        super().__init__(coordinator, serial, "channel_scan")

    async def async_press(self) -> None:
        """Start the scan through the coordinator use case."""
        await self.async_require_admin()
        await self.coordinator.async_start_channel_scan(self._context)


class LinksysSpeedTestButton(LinksysEntity, ButtonEntity):
    """Start a manual speed check from the hub."""

    def __init__(self, coordinator: LinksysCoordinator, serial: str) -> None:
        """Create the button."""
        super().__init__(coordinator, serial, "speed_test")

    async def async_press(self) -> None:
        """Start the speed check through the coordinator use case."""
        await self.async_require_admin()
        await self.coordinator.async_start_speed_test(self._context)


def _factory(coordinator: LinksysCoordinator, node: Node) -> list[Entity]:
    entities: list[Entity] = [LinksysRebootButton(coordinator, node.serial)]
    if node.role is NodeRole.PRIMARY:
        snap = coordinator.data
        entities.append(LinksysFirmwareCheckButton(coordinator, node.serial))
        entities.append(LinksysFirmwareUpdateButton(coordinator, node.serial))
        if snap.channel_scan_running is not None:
            entities.append(LinksysChannelScanButton(coordinator, node.serial))
        if snap.speed_test is not None:
            entities.append(LinksysSpeedTestButton(coordinator, node.serial))
    return entities


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LinksysConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up reboot buttons for every node."""
    async_add_node_entities(entry, async_add_entities, _factory)

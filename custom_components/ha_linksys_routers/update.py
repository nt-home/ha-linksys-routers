"""Update platform: firmware status per node, with opt-in install."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.update import (
    UpdateDeviceClass,
    UpdateEntity,
    UpdateEntityFeature,
)

from .const import OPT_ALLOW_FIRMWARE_INSTALL
from .entity import LinksysEntity, async_add_node_entities

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity import Entity
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import LinksysConfigEntry, LinksysCoordinator
    from .domain.models import Node

PARALLEL_UPDATES = 0


class LinksysFirmwareUpdate(LinksysEntity, UpdateEntity):
    """Firmware version and availability of one node."""

    _attr_device_class = UpdateDeviceClass.FIRMWARE

    def __init__(self, coordinator: LinksysCoordinator, serial: str) -> None:
        """Create the update entity."""
        super().__init__(coordinator, serial, "firmware")

    @property
    def entity_picture(self) -> str | None:
        """Show the standard icon like every other entity, not the brand picture."""
        return None

    @property
    def supported_features(self) -> UpdateEntityFeature:
        """Offer install only when the owner allowed it in the options."""
        options = self.coordinator.config_entry.options
        if options.get(OPT_ALLOW_FIRMWARE_INSTALL, False):
            return UpdateEntityFeature.INSTALL | UpdateEntityFeature.PROGRESS
        return UpdateEntityFeature(0)

    @property
    def in_progress(self) -> bool:
        """Return True while the router installs firmware on this node."""
        node = self.node
        status = None if node is None else self.snapshot.firmware.get(node.device_id)
        return bool(status and status.update_pending)

    @property
    def update_percentage(self) -> int | None:
        """Return the install progress reported by the router."""
        node = self.node
        status = None if node is None else self.snapshot.firmware.get(node.device_id)
        return status.progress_percent if status and status.update_pending else None

    async def async_install(
        self, version: str | None, backup: bool, **kwargs: Any
    ) -> None:
        """Install the offered firmware; the router updates every node at once."""
        await self.async_require_admin()
        await self.coordinator.async_update_firmware(self._context)

    @property
    def installed_version(self) -> str | None:
        """Return the installed firmware version."""
        node = self.node
        return None if node is None else node.firmware

    @property
    def latest_version(self) -> str | None:
        """Return the newest known version, or the installed one."""
        node = self.node
        if node is None:
            return None
        status = self.snapshot.firmware.get(node.device_id)
        if status and status.available_version:
            return status.available_version
        return node.firmware


def _factory(coordinator: LinksysCoordinator, node: Node) -> list[Entity]:
    return [LinksysFirmwareUpdate(coordinator, node.serial)]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LinksysConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up firmware update entities for every node."""
    async_add_node_entities(entry, async_add_entities, _factory)

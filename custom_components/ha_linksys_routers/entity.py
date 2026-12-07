"""Shared entity base and dynamic node-entity helper."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.core import callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .application.audit import audit
from .application.events import EventType
from .const import DOMAIN
from .coordinator import LinksysCoordinator

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.helpers.entity import Entity
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .application.events import LinksysEvent
    from .coordinator import LinksysConfigEntry
    from .domain.models import HubSnapshot, Node


class LinksysEntity(CoordinatorEntity[LinksysCoordinator]):
    """Base entity bound to one mesh node (the hub is the primary node)."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: LinksysCoordinator, serial: str, key: str) -> None:
        """Create the entity for a node serial and entity key."""
        super().__init__(coordinator)
        self._serial = serial
        self._attr_unique_id = f"{serial}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, serial)})

    @property
    def snapshot(self) -> HubSnapshot:
        """Return the latest published snapshot."""
        return self.coordinator.data

    @property
    def node(self) -> Node | None:
        """Return this entity's node when still present."""
        return self.snapshot.node_by_serial.get(self._serial)

    @property
    def user_id(self) -> str | None:
        """Return the id of the user behind the current call, if any."""
        return self._context.user_id if self._context else None

    async def async_require_admin(self) -> None:
        """Allow only administrators (or internal callers) to change the hub.

        ``button.press`` is open to every signed-in user, so a state-changing
        press checks the caller here, like the admin-only ``reboot_node`` action.
        """
        user_id = self.user_id
        if user_id is None:
            return
        user = await self.hass.auth.async_get_user(user_id)
        if user is None or not user.is_admin:
            audit("access", "denied", self.coordinator.config_entry.entry_id, user_id)
            raise Unauthorized(context=self._context, entity_id=self.entity_id)

    @property
    def available(self) -> bool:
        """Entities are unavailable when the hub or the node is unreachable."""
        return super().available and self.node is not None


@callback
def async_add_node_entities(
    entry: LinksysConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    factory: Callable[[LinksysCoordinator, Node], list[Entity]],
) -> None:
    """Create entities for current nodes and for nodes that appear later."""
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def _add_new() -> None:
        new = [n for n in coordinator.data.nodes if n.serial not in known]
        if not new:
            return
        known.update(n.serial for n in new)
        async_add_entities([e for n in new for e in factory(coordinator, n)])

    @callback
    def _forget(event: LinksysEvent) -> None:
        # A removed node loses its entities, so a node that returns needs new ones.
        if event.type is EventType.NODE_REMOVED and event.node_serial:
            known.discard(event.node_serial)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))
    entry.async_on_unload(coordinator.async_subscribe_events(_forget))

"""Shared entity base and dynamic node-entity helper."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .application.audit import async_audit_refusal
from .application.events import EventType
from .const import DOMAIN
from .coordinator import LinksysCoordinator

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import HomeAssistant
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
        entry_id = self.coordinator.config_entry.entry_id
        if await async_audit_refusal(self.hass, self.user_id, entry_id):
            raise Unauthorized(context=self._context, entity_id=self.entity_id)

    @property
    def available(self) -> bool:
        """Entities are unavailable when the hub or the node is unreachable."""
        return super().available and self.node is not None


@callback
def other_hub_of(
    hass: HomeAssistant, entry: LinksysConfigEntry, platform: str, unique_id: str
) -> LinksysConfigEntry | None:
    """Return the other enabled hub that already has this entity, if any.

    Home Assistant hands a registered entity to whichever hub adds it first, so
    a router could take over an entity by claiming its serial number or MAC.
    """
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(platform, DOMAIN, unique_id)
    known = registry.async_get(entity_id) if entity_id else None
    if known is None or known.config_entry_id in (None, entry.entry_id):
        return None
    owner = hass.config_entries.async_get_entry(known.config_entry_id)
    return None if owner is None or owner.disabled_by else owner


@callback
def _held_by_other_hub(
    hass: HomeAssistant, entry: LinksysConfigEntry, serial: str
) -> bool:
    """Return True while another hub lists the node, or is not loaded.

    A hub that is down must keep its nodes, or a router that claims them during
    the outage would have them. A replaced router has to be removed or disabled.
    """
    owner = other_hub_of(hass, entry, "update", f"{serial}_firmware")
    if owner is None:
        return False
    if owner.state is ConfigEntryState.LOADED:
        return serial in owner.runtime_data.data.node_by_serial
    return True


@callback
def nodes_of_hub(entry: LinksysConfigEntry) -> list[Node]:
    """Return the nodes this hub may create entities for."""
    coordinator = entry.runtime_data
    return [
        node
        for node in coordinator.data.nodes
        if node.serial == entry.unique_id
        or not _held_by_other_hub(coordinator.hass, entry, node.serial)
    ]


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
        # The devices of these serials were removed: a node that returns is new.
        known.difference_update(coordinator.foreign_serials)
        new = [n for n in nodes_of_hub(entry) if n.serial not in known]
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

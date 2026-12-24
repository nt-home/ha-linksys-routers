"""Device tracker platform: presence for opted-in clients only."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from homeassistant.components.device_tracker import ScannerEntity, SourceType
from homeassistant.core import CALLBACK_TYPE, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DEFAULT_CONSIDER_HOME,
    MAX_TRACKERS,
    OPT_CONSIDER_HOME,
    OPT_TRACK_ALL,
    OPT_TRACKED_CLIENTS,
)
from .coordinator import LinksysCoordinator
from .entity import other_hub_of

if TYPE_CHECKING:
    from datetime import datetime

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import LinksysConfigEntry
    from .domain.models import Client

PARALLEL_UPDATES = 0


class LinksysTracker(CoordinatorEntity[LinksysCoordinator], ScannerEntity):
    """Presence of one network client, from live connection state."""

    _attr_has_entity_name = True
    _attr_source_type = SourceType.ROUTER

    def __init__(
        self,
        coordinator: LinksysCoordinator,
        client: Client,
        consider_home: int,
        *,
        enabled_default: bool,
    ) -> None:
        """Create the tracker keyed by the client MAC address."""
        super().__init__(coordinator)
        self._mac = client.mac
        self._consider_home = consider_home
        self._last_seen: float | None = time.monotonic() if client.connected else None
        self._was_connected = client.connected
        self._expiry: CALLBACK_TYPE | None = None
        self._attr_unique_id = client.mac
        self._attr_entity_registry_enabled_default = enabled_default
        self._attr_name = None
        self._attr_device_info = DeviceInfo(
            connections={("mac", client.mac)}, name=client.name
        )

    def _client(self) -> Client | None:
        return self.coordinator.data.client_by_mac.get(self._mac)

    async def async_added_to_hass(self) -> None:
        """Cancel a pending consider-home expiry when the entity goes away."""
        await super().async_added_to_hass()
        self.async_on_remove(self._cancel_expiry)

    @callback
    def _handle_coordinator_update(self) -> None:
        client = self._client()
        connected = client is not None and client.connected
        if connected or self._was_connected:
            # This runs only when the data changed, so the client was home until
            # now, however long ago the previous call was.
            self._last_seen = time.monotonic()
        self._was_connected = connected
        if connected:
            self._cancel_expiry()
        else:
            self._schedule_expiry()
        super()._handle_coordinator_update()

    @callback
    def _schedule_expiry(self) -> None:
        """Write the state again when the consider-home window ends.

        The coordinator only notifies on a change, so the moment a departed
        client turns away is timed here instead of waiting for new data.
        """
        if self._last_seen is None or self._expiry is not None:
            return
        remaining = self._last_seen + self._consider_home - time.monotonic()
        if remaining > 0:
            self._expiry = async_call_later(self.hass, remaining, self._async_expire)

    @callback
    def _async_expire(self, _now: datetime) -> None:
        self._expiry = None
        self.async_write_ha_state()

    @callback
    def _cancel_expiry(self) -> None:
        if self._expiry is not None:
            self._expiry()
            self._expiry = None

    @property
    def mac_address(self) -> str:
        """Return the client MAC address."""
        return self._mac

    @property
    def is_connected(self) -> bool:
        """Return True while connected or within the consider-home window."""
        client = self._client()
        if client is not None and client.connected:
            return True
        if self._last_seen is None:
            return False
        return time.monotonic() - self._last_seen < self._consider_home

    @property
    def extra_state_attributes(self) -> dict[str, str]:
        """Expose only the connected node name and connection type."""
        client = self._client()
        attrs: dict[str, str] = {}
        if client is None or not client.connected:
            return attrs
        if client.connection_type:
            attrs["connection_type"] = client.connection_type
        for node in self.coordinator.data.nodes:
            if node.device_id == client.node_device_id:
                attrs["connected_node"] = node.name
        return attrs


def _tracks(entry: LinksysConfigEntry, mac: str) -> bool:
    """Return True when the options of the hub ask for a tracker of this client."""
    options = entry.options
    return bool(options.get(OPT_TRACK_ALL)) or mac in options.get(
        OPT_TRACKED_CLIENTS, []
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LinksysConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create trackers for selected clients (or all when opted in)."""
    coordinator = entry.runtime_data
    track_all: bool = entry.options.get(OPT_TRACK_ALL, False)
    selected = set(entry.options.get(OPT_TRACKED_CLIENTS, []))
    consider = int(entry.options.get(OPT_CONSIDER_HOME, DEFAULT_CONSIDER_HOME))
    known: set[str] = set()

    @callback
    def _tracked_elsewhere(mac: str) -> bool:
        # Presence stays with the hub that tracks the client, or another router
        # could report somebody as home.
        owner = other_hub_of(hass, entry, "device_tracker", mac)
        return owner is not None and _tracks(owner, mac)

    @callback
    def _add_new() -> None:
        new = [
            c
            for c in coordinator.data.clients
            if c.mac not in known
            and (c.mac in selected or track_all)
            and not _tracked_elsewhere(c.mac)
        ]
        # Selected clients always get a tracker; "track all" fills what is left.
        new = sorted(new, key=lambda c: c.mac not in selected)
        chosen = sum(c.mac in selected for c in new)
        new = new[: max(MAX_TRACKERS - len(known), chosen)]
        if not new:
            return
        known.update(c.mac for c in new)
        async_add_entities(
            [
                LinksysTracker(
                    coordinator,
                    c,
                    consider,
                    enabled_default=c.mac in selected,
                )
                for c in new
            ]
        )

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))

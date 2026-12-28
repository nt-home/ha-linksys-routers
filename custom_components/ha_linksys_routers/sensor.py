"""Sensor platform."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfDataRate,
    UnitOfTime,
)
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er

from .application.events import EventType
from .const import DOMAIN
from .domain.models import LINK_OTHER, LINK_STATES, NetworkMode, NodeRole
from .entity import LinksysEntity, async_add_node_entities, nodes_of_hub

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity import Entity
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
    from homeassistant.helpers.typing import StateType

    from .application.events import LinksysEvent
    from .coordinator import LinksysConfigEntry, LinksysCoordinator
    from .domain.models import HubSnapshot, Node

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class LinksysSensorDescription(SensorEntityDescription):
    """Sensor description with a value function over node and snapshot."""

    value_fn: Callable[[Node, HubSnapshot], StateType | datetime]
    exists_fn: Callable[[Node, HubSnapshot], bool] = lambda _n, _s: True


_WORD_BREAK = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|[_\-\s]+")


def _sentence(value: str | None) -> str | None:
    """Return a router status word in sentence case (e.g. Not available)."""
    if not value:
        return None
    text = " ".join(part for part in _WORD_BREAK.split(value) if part).lower()
    return text[:1].upper() + text[1:]


def _parent_name(node: Node, snap: HubSnapshot) -> str | None:
    for other in snap.nodes:
        if other.device_id == node.parent_device_id:
            return other.name
    return None


DFS_STATES = ("enabled", "disabled", "unsupported")


def _dfs_state(_node: Node, snap: HubSnapshot) -> str | None:
    """Return whether DFS channels are enabled, off, or not offered by the radio."""
    settings = snap.settings
    if settings is None or settings.dfs_supported is None:
        return None
    if not settings.dfs_supported:
        return "unsupported"
    if settings.dfs_enabled is None:
        return None
    return "enabled" if settings.dfs_enabled else "disabled"


def _firmware_checked(node: Node, snap: HubSnapshot) -> datetime | None:
    status = snap.firmware.get(node.device_id)
    return None if status is None else status.last_check


# The states of the Internet status sensor. Listing them as enum options is
# what makes the automation editor offer them in a state trigger or condition.
WAN_STATES = ("connected", "connecting", "disconnected", "other")
NODE_STATES = ("online", "offline")


def _wan_state(_node: Node, snap: HubSnapshot) -> str | None:
    """Return the WAN status as one of the listed states."""
    status = snap.wan.status
    if status is None:
        return None
    return status if status in WAN_STATES else "other"


HUB_SENSORS: tuple[LinksysSensorDescription, ...] = (
    LinksysSensorDescription(
        key="wan_status",
        translation_key="wan_status",
        device_class=SensorDeviceClass.ENUM,
        options=list(WAN_STATES),
        value_fn=_wan_state,
    ),
    LinksysSensorDescription(
        key="wan_ip",
        translation_key="wan_ip",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda _n, s: s.wan.ip_address,
    ),
    LinksysSensorDescription(
        key="operating_mode",
        translation_key="operating_mode",
        device_class=SensorDeviceClass.ENUM,
        options=[m.value for m in NetworkMode],
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda _n, s: s.mode.value,
    ),
    LinksysSensorDescription(
        key="firmware_version",
        translation_key="firmware_version",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda n, _s: n.firmware,
    ),
    LinksysSensorDescription(
        key="dfs_status",
        translation_key="dfs_status",
        device_class=SensorDeviceClass.ENUM,
        options=list(DFS_STATES),
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_dfs_state,
        exists_fn=lambda _n, s: _dfs_state(_n, s) is not None,
    ),
    LinksysSensorDescription(
        key="mesh_node_count",
        translation_key="mesh_node_count",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda _n, s: len(s.nodes),
    ),
    LinksysSensorDescription(
        key="clients_total",
        translation_key="clients_total",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda _n, s: sum(1 for c in s.clients if c.connected),
        exists_fn=lambda _n, s: s.mode is NetworkMode.ROUTER,
    ),
    LinksysSensorDescription(
        key="online_since",
        translation_key="online_since",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda _n, s: s.stats.online_since,
        exists_fn=lambda _n, s: s.stats.online_since is not None,
    ),
    LinksysSensorDescription(
        key="cpu_load",
        translation_key="cpu_load",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda _n, s: s.stats.cpu_load,
        exists_fn=lambda _n, s: s.stats.cpu_load is not None,
    ),
    LinksysSensorDescription(
        key="memory_load",
        translation_key="memory_load",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda _n, s: s.stats.memory_load,
        exists_fn=lambda _n, s: s.stats.memory_load is not None,
    ),
)


def _speed_attr(name: str) -> Callable[[Node, HubSnapshot], StateType | datetime]:
    def _value(_n: Node, snap: HubSnapshot) -> StateType | datetime:
        latest = snap.speed_test.latest if snap.speed_test else None
        return getattr(latest, name, None)

    return _value


def _speed_text(name: str) -> Callable[[Node, HubSnapshot], StateType | datetime]:
    value = _speed_attr(name)

    def _text(node: Node, snap: HubSnapshot) -> StateType | datetime:
        raw = value(node, snap)
        return _sentence(raw) if isinstance(raw, str) else raw

    return _text


def _has_speed_test(_n: Node, snap: HubSnapshot) -> bool:
    return snap.speed_test is not None


SPEED_TEST_SENSORS: tuple[LinksysSensorDescription, ...] = (
    LinksysSensorDescription(
        key="speed_test_download",
        translation_key="speed_test_download",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=1,
        value_fn=_speed_attr("download_mbps"),
        exists_fn=_has_speed_test,
    ),
    LinksysSensorDescription(
        key="speed_test_upload",
        translation_key="speed_test_upload",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=1,
        value_fn=_speed_attr("upload_mbps"),
        exists_fn=_has_speed_test,
    ),
    LinksysSensorDescription(
        key="speed_test_latency",
        translation_key="speed_test_latency",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MILLISECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_speed_attr("latency_ms"),
        exists_fn=_has_speed_test,
    ),
    LinksysSensorDescription(
        key="speed_test_last_run",
        translation_key="speed_test_last_run",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_speed_attr("timestamp"),
        exists_fn=_has_speed_test,
    ),
    LinksysSensorDescription(
        key="speed_test_result",
        translation_key="speed_test_result",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=_speed_text("exit_code"),
        exists_fn=_has_speed_test,
    ),
)

NODE_SENSORS: tuple[LinksysSensorDescription, ...] = (
    LinksysSensorDescription(
        key="client_count",
        translation_key="client_count",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda n, _s: n.client_count,
    ),
    LinksysSensorDescription(
        key="parent_node",
        translation_key="parent_node",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_parent_name,
        exists_fn=lambda n, _s: n.role is NodeRole.CHILD,
    ),
    LinksysSensorDescription(
        key="backhaul_type",
        translation_key="backhaul_type",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda n, _s: (
            _sentence(n.backhaul.connection_type) if n.backhaul else None
        ),
        exists_fn=lambda n, _s: n.role is NodeRole.CHILD,
    ),
    LinksysSensorDescription(
        key="backhaul_speed",
        translation_key="backhaul_speed",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda n, _s: n.backhaul.speed_mbps if n.backhaul else None,
        exists_fn=lambda n, _s: n.role is NodeRole.CHILD,
    ),
    LinksysSensorDescription(
        key="signal_strength",
        translation_key="signal_strength",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda n, _s: n.backhaul.signal_dbm if n.backhaul else None,
        exists_fn=lambda n, _s: n.role is NodeRole.CHILD,
    ),
    LinksysSensorDescription(
        key="firmware_checked",
        translation_key="firmware_checked",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_firmware_checked,
        exists_fn=lambda n, s: _firmware_checked(n, s) is not None,
    ),
    LinksysSensorDescription(
        key="ipv4_address",
        translation_key="ipv4_address",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda n, _s: n.ip_address,
    ),
    LinksysSensorDescription(
        key="ipv6_address",
        translation_key="ipv6_address",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda n, _s: n.ipv6_address,
        exists_fn=lambda n, _s: n.ipv6_address is not None,
    ),
)


class LinksysSensor(LinksysEntity, SensorEntity):
    """A sensor reading one value from the snapshot."""

    entity_description: LinksysSensorDescription

    def __init__(
        self,
        coordinator: LinksysCoordinator,
        serial: str,
        description: LinksysSensorDescription,
    ) -> None:
        """Create the sensor."""
        super().__init__(coordinator, serial, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType | datetime:
        """Return the sensor value, or None when unknown."""
        node = self.node
        if node is None:
            return None
        return self.entity_description.value_fn(node, self.snapshot)


class LinksysNodeStatusSensor(LinksysEntity, SensorEntity):
    """Whether a mesh node is switched on and reachable, as online or offline.

    It does not depend on the internet connection. The primary node is online
    while Home Assistant reaches it and offline when it does not, so this
    sensor stays available when the primary node is off. A child node is
    reported by the primary node, so it is unavailable while that node is.
    """

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(NODE_STATES)

    def __init__(self, coordinator: LinksysCoordinator, serial: str) -> None:
        """Create the sensor."""
        super().__init__(coordinator, serial, "node_status")

    @property
    def available(self) -> bool:
        """Report offline, not unavailable, when the primary node is unreachable."""
        node = self.node
        if node is not None and node.role is NodeRole.PRIMARY:
            return True
        return super().available

    @property
    def native_value(self) -> str | None:
        """Return online or offline, or None when the node is unknown."""
        node = self.node
        if node is None:
            return None
        return "online" if self.coordinator.node_reachable(node.serial) else "offline"


class LinksysPortSensor(LinksysEntity, SensorEntity):
    """Link state of the WAN port (no index) or of one LAN port (1-based)."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [*LINK_STATES, LINK_OTHER]
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self, coordinator: LinksysCoordinator, serial: str, lan_port: int | None
    ) -> None:
        """Create the sensor for the WAN port or LAN port number ``lan_port``."""
        key = "wan_port" if lan_port is None else f"lan_port_{lan_port}"
        super().__init__(coordinator, serial, key)
        self._lan_port = lan_port
        if lan_port is not None:
            self._attr_translation_key = "lan_port"
            self._attr_translation_placeholders = {"port": str(lan_port)}

    @property
    def native_value(self) -> str | None:
        """Return the link state, or None when the router does not report it."""
        ports = self.snapshot.ports
        if ports is None:
            return None
        if self._lan_port is None:
            return ports.wan
        index = self._lan_port - 1
        return ports.lan[index] if index < len(ports.lan) else None


class LinksysChannelSensor(LinksysEntity, SensorEntity):
    """The Wi-Fi channel number one radio of a node uses, for example 11 or 44.

    A node the router leaves out of its channel list shows the channel other
    nodes hear it on. It has no state class: an average of channel numbers means
    nothing.
    """

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self, coordinator: LinksysCoordinator, serial: str, band: str, index: int
    ) -> None:
        """Create the sensor for radio number ``index`` (1-based) of ``band``."""
        suffix = "" if index == 1 else f"_{index}"
        key = f"wifi_channel_{band.lower().replace('.', '_')}{suffix}"
        super().__init__(coordinator, serial, key)
        self._band = band
        self._index = index
        label = band.replace("GHz", " GHz")
        self._attr_translation_key = "wifi_channel"
        self._attr_translation_placeholders = {
            "radio": label if index == 1 else f"{label} ({index})"
        }

    @property
    def native_value(self) -> int | None:
        """Return the channel, or None when the router does not report it."""
        node = self.node
        if node is None:
            return None
        return next(
            (
                radio.channel
                for radio in (*node.channels, *node.heard_channels)
                if (radio.band, radio.index) == (self._band, self._index)
            ),
            None,
        )


@callback
def _async_add_channel_sensors(
    entry: LinksysConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Create a channel sensor for each radio, once the router reports it.

    A router that is scanning, or a node that is still starting, reports its
    channels later than the node itself, so radios are followed one by one. A
    node the router leaves out gets the radios of its model, which are unknown
    unless another node hears them.
    """
    coordinator = entry.runtime_data
    known: set[tuple[str, str, int]] = set()

    @callback
    def _add_new() -> None:
        known.difference_update(
            [key for key in known if key[0] in coordinator.foreign_serials]
        )
        new = [
            key
            for node in nodes_of_hub(entry)
            for band, index in coordinator.data.radios_of(node)
            if (key := (node.serial, band, index)) not in known
        ]
        if new:
            known.update(new)
            async_add_entities([LinksysChannelSensor(coordinator, *k) for k in new])

    @callback
    def _forget(event: LinksysEvent) -> None:
        if event.type is EventType.NODE_REMOVED:
            known.difference_update(
                [key for key in known if key[0] == event.node_serial]
            )

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))
    entry.async_on_unload(coordinator.async_subscribe_events(_forget))


def _port_sensors(coordinator: LinksysCoordinator, node: Node) -> list[Entity]:
    ports = coordinator.data.ports
    if ports is None:
        return []
    sensors: list[Entity] = []
    if ports.wan is not None:
        sensors.append(LinksysPortSensor(coordinator, node.serial, None))
    sensors.extend(
        LinksysPortSensor(coordinator, node.serial, number)
        for number in range(1, len(ports.lan) + 1)
    )
    return sensors


def _remove_legacy_entities(coordinator: LinksysCoordinator, node: Node) -> None:
    """Drop the combined IP address sensor that the IPv4 and IPv6 sensors replace."""
    registry = er.async_get(coordinator.hass)
    entity_id = registry.async_get_entity_id(
        "sensor", DOMAIN, f"{node.serial}_ip_address"
    )
    if entity_id is not None:
        registry.async_remove(entity_id)


def _factory(coordinator: LinksysCoordinator, node: Node) -> list[Entity]:
    _remove_legacy_entities(coordinator, node)
    descriptions = list(NODE_SENSORS)
    ports: list[Entity] = []
    if node.role is NodeRole.PRIMARY:
        descriptions = [*HUB_SENSORS, *SPEED_TEST_SENSORS, *descriptions]
        ports = _port_sensors(coordinator, node)
    snap = coordinator.data
    return [
        LinksysNodeStatusSensor(coordinator, node.serial),
        *ports,
        *(
            LinksysSensor(coordinator, node.serial, d)
            for d in descriptions
            if d.exists_fn(node, snap)
        ),
    ]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LinksysConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors for every node."""
    async_add_node_entities(entry, async_add_entities, _factory)
    _async_add_channel_sensors(entry, async_add_entities)

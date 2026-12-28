"""Immutable domain models published as the refresh snapshot."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING

from .catalog import family_of

if TYPE_CHECKING:
    from collections.abc import Mapping

    from .catalog import ProductFamily


class NetworkMode(StrEnum):
    """How the hub is operating."""

    ROUTER = "router"
    BRIDGE = "bridge"
    UNKNOWN = "unknown"


class NodeRole(StrEnum):
    """Role of a mesh node."""

    PRIMARY = "primary"
    CHILD = "child"


@dataclass(frozen=True, slots=True)
class ConnectionSettings:
    """Decrypted connection details of one hub; the password stays out of reprs."""

    host: str
    port: int
    use_ssl: bool
    verify_ssl: bool
    password: str = field(repr=False)
    fingerprint: str | None = None


@dataclass(frozen=True, slots=True)
class HubIdentity:
    """Unauthenticated identity of the primary node."""

    serial: str
    model: str
    firmware: str
    hardware: str | None = None
    manufacturer: str = "Linksys"
    services: frozenset[str] = frozenset()

    @property
    def family(self) -> ProductFamily:
        """Return the product family of the hub."""
        return family_of(self.model)

    def offers(self, service: str) -> bool:
        """Return True when the advertised services include ``service``.

        ``service`` is a path below ``http://linksys.com/jnap/`` without the
        version suffix, for example ``router/Router``. An empty services list
        offers nothing, so an unadvertised action is never called.
        """
        return any(s.split("/jnap/", 1)[-1].startswith(service) for s in self.services)


@dataclass(frozen=True, slots=True)
class WanStatus:
    """WAN connectivity facts."""

    connected: bool | None
    status: str | None
    wan_type: str | None
    ip_address: str | None
    mode: NetworkMode


@dataclass(frozen=True, slots=True)
class Backhaul:
    """Uplink description for one child node."""

    connection_type: str | None
    speed_mbps: float | None
    signal_dbm: int | None
    parent_ip: str | None


# Wi-Fi bands as the router names them.
BAND_2_4_GHZ = "2.4GHz"
BAND_5_GHZ = "5GHz"
BAND_6_GHZ = "6GHz"
WIFI_BANDS = (BAND_2_4_GHZ, BAND_5_GHZ, BAND_6_GHZ)


@dataclass(frozen=True, slots=True)
class RadioChannel:
    """The channel one radio of a node uses.

    ``index`` tells radios of the same band apart (1 for the first), since some
    nodes have two 5 GHz radios.
    """

    band: str
    channel: int
    index: int = 1


@dataclass(frozen=True, slots=True)
class Node:
    """One mesh node (primary or child)."""

    device_id: str
    serial: str
    name: str
    model: str
    role: NodeRole
    online: bool
    firmware: str | None = None
    hardware: str | None = None
    mac: str | None = None
    ip_address: str | None = None
    ipv6_address: str | None = None
    parent_device_id: str | None = None
    location: str | None = None
    client_count: int | None = None
    backhaul: Backhaul | None = None
    # Empty while the router does not report the channels of this node.
    channels: tuple[RadioChannel, ...] = ()
    # What other nodes hear of this one, read only when ``channels`` is empty.
    heard_channels: tuple[RadioChannel, ...] = ()


@dataclass(frozen=True, slots=True)
class Client:
    """One network client as seen in the device list."""

    mac: str
    name: str
    connected: bool
    connection_type: str | None = None
    node_device_id: str | None = None
    ip_address: str | None = None


@dataclass(frozen=True, slots=True)
class FirmwareStatus:
    """Firmware update state for one node."""

    available_version: str | None
    update_pending: bool = False
    progress_percent: int | None = None
    last_check: datetime | None = None


@dataclass(frozen=True, slots=True)
class SystemStats:
    """Optional system statistics for the hub."""

    cpu_load: float | None = None
    memory_load: float | None = None
    online_since: datetime | None = None


# Link states of an Ethernet port, as the enum options of its sensor.
LINK_STATES = ("no_link", "10mbps", "100mbps", "1gbps", "2_5gbps", "5gbps", "10gbps")
LINK_OTHER = "other"


@dataclass(frozen=True, slots=True)
class EthernetPorts:
    """Link state of the WAN port and of each LAN port (``LINK_STATES`` or other)."""

    wan: str | None = None
    lan: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class HubSettings:
    """Hub settings; None means the router does not report them."""

    guest_enabled: bool | None = None
    upnp_enabled: bool | None = None
    # DFS (5 GHz radar-sharing channels): None when the router lacks it.
    dfs_supported: bool | None = None
    dfs_enabled: bool | None = None
    # The other UPnP flags; the router needs them sent back with a change.
    upnp_users_can_configure: bool | None = None
    upnp_users_can_disable_wan: bool | None = None


SPEED_TEST_SUCCESS = "Success"
# The first version of the core service whose hub can restart a child node.
SERVICE_CHILD_REBOOT = "core/Core8"


@dataclass(frozen=True, slots=True)
class SpeedTestResult:
    """One finished speed check as reported by the hub."""

    result_id: int | None
    timestamp: datetime | None
    exit_code: str
    download_mbps: float | None = None
    upload_mbps: float | None = None
    latency_ms: float | None = None
    server_id: str | None = None

    @property
    def success(self) -> bool:
        """Return True when the hub finished the test with usable numbers."""
        return self.exit_code == SPEED_TEST_SUCCESS


@dataclass(frozen=True, slots=True)
class SpeedTestState:
    """Speed check activity: whether one is running and the last finished one."""

    running: bool
    latest: SpeedTestResult | None = None


@dataclass(frozen=True, slots=True)
class FastSnapshot:
    """Data refreshed on the fast interval.

    ``channel_scan_running`` and ``speed_test`` are None when the firmware does
    not offer the feature.
    """

    wan: WanStatus
    nodes: tuple[Node, ...]
    clients: tuple[Client, ...] = ()
    channel_scan_running: bool | None = None
    speed_test: SpeedTestState | None = None
    ports: EthernetPorts | None = None


@dataclass(frozen=True, slots=True)
class SlowSnapshot:
    """Data refreshed on the slow interval.

    ``firmware`` is None when the router refused the read, which is not the
    same as a router that reports no status.
    """

    firmware: Mapping[str, FirmwareStatus] | None = field(
        default_factory=lambda: MappingProxyType({})
    )
    stats: SystemStats = SystemStats()
    settings: HubSettings | None = None


@dataclass(frozen=True, slots=True)
class HubSnapshot:
    """Immutable data published by the coordinator on every refresh."""

    identity: HubIdentity
    wan: WanStatus
    nodes: tuple[Node, ...]
    clients: tuple[Client, ...]
    firmware: Mapping[str, FirmwareStatus]
    stats: SystemStats
    channel_scan_running: bool | None = None
    speed_test: SpeedTestState | None = None
    ports: EthernetPorts | None = None
    settings: HubSettings | None = None
    node_by_serial: dict[str, Node] = field(init=False, repr=False, compare=False)
    client_by_mac: dict[str, Client] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        """Index nodes and clients once, since every entity looks them up."""
        object.__setattr__(self, "node_by_serial", {n.serial: n for n in self.nodes})
        object.__setattr__(self, "client_by_mac", {c.mac: c for c in self.clients})

    @property
    def mode(self) -> NetworkMode:
        """Return the hub operating mode."""
        return self.wan.mode

    @property
    def primary(self) -> Node | None:
        """Return the primary node when present."""
        return next((n for n in self.nodes if n.role is NodeRole.PRIMARY), None)

    def can_reboot(self, node: Node) -> bool:
        """Return True when the hub can restart the node: itself, or a child."""
        return node.role is NodeRole.PRIMARY or self.identity.offers(
            SERVICE_CHILD_REBOOT
        )

    def radios_of(self, node: Node) -> tuple[tuple[str, int], ...]:
        """Return the band and index of each radio the node is known to have.

        A hub can leave an online node, or one of its radios, out of its channel
        list. Nodes of one model have the same radios, so the radios that any
        node of that model reports count for every one of them.
        """
        return tuple(
            dict.fromkeys(
                (radio.band, radio.index)
                for other in (node, *self.nodes)
                if other.model == node.model
                for radio in (*other.channels, *other.heard_channels)
            )
        )

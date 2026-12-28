"""Allow-list mapping of hostile JNAP payloads into domain models."""

from __future__ import annotations

import math
import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from ..domain.models import (
    BAND_2_4_GHZ,
    BAND_5_GHZ,
    BAND_6_GHZ,
    LINK_OTHER,
    LINK_STATES,
    WIFI_BANDS,
    Backhaul,
    Client,
    EthernetPorts,
    FirmwareStatus,
    HubIdentity,
    HubSettings,
    NetworkMode,
    Node,
    NodeRole,
    RadioChannel,
    SpeedTestResult,
    SpeedTestState,
    SystemStats,
    WanStatus,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

_MAX_ITEMS = 1000
_MAX_PORTS = 32
_MAX_RADIOS = 8
# The highest Wi-Fi channel number in any band (6 GHz).
_MAX_CHANNEL = 233
# The highest 2.4 GHz channel, and the range of 5 GHz channels.
_MAX_CHANNEL_2_4 = 14
_CHANNELS_5 = (32, 177)
_MAC_RE = re.compile(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}")
# An uptime beyond this is not a real boot time (and would overflow a date).
_MAX_UPTIME_SECONDS = 100 * 365 * 24 * 3600
# Home Assistant accepts no longer entity state.
_MAX_TEXT = 255
# Plausible Wi-Fi signal levels in dBm.
_RSSI_RANGE = (-150, 0)
# Invisible characters that emoji and some scripts need between two letters.
_JOINERS = "\u200c\u200d"
# Characters that start HTML or Markdown markup, and the look-alikes shown instead.
_MARKUP = str.maketrans(
    {
        "<": "\u2039",
        ">": "\u203a",
        "[": "(",
        "]": ")",
        '"': "\u201d",
        "`": "\u2019",
    }
)


def _str(value: object) -> str | None:
    """Return router text as short plain text, or None when nothing is left.

    Names reach events, notifications and dashboards that may render markup, so
    markup characters are replaced and control characters are removed, once, here.
    """
    if not isinstance(value, str):
        return None
    text = " ".join(value.strip()[:_MAX_TEXT].split())
    if not text.isprintable():
        text = "".join(ch for ch in text if ch.isprintable() or ch in _JOINERS)
    text = text.strip(f" {_JOINERS}")
    return text.translate(_MARKUP) or None


def _dicts(value: object) -> list[Mapping[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value[:_MAX_ITEMS] if isinstance(item, dict)]


def _num(value: object) -> float | None:
    """Return a finite number, or None for anything else (NaN, infinity, huge)."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        number = float(value)
    except ValueError, OverflowError:
        return None
    return number if math.isfinite(number) else None


def map_identity(output: Mapping[str, Any]) -> HubIdentity | None:
    """Map core/GetDeviceInfo; return None when the serial is missing."""
    serial = _str(output.get("serialNumber"))
    if serial is None:
        return None
    services = output.get("services")
    return HubIdentity(
        serial=serial,
        model=_str(output.get("modelNumber")) or "Linksys",
        firmware=_str(output.get("firmwareVersion")) or "unknown",
        hardware=_str(output.get("hardwareVersion")),
        manufacturer=_str(output.get("manufacturer")) or "Linksys",
        services=frozenset(
            s for s in (services if isinstance(services, list) else []) if _str(s)
        ),
    )


def is_primary_mode(output: Mapping[str, Any]) -> bool:
    """Return False only when GetDeviceMode explicitly says not-master."""
    mode = _str(output.get("mode"))
    return mode is None or mode.lower() == "master"


def map_wan(output: Mapping[str, Any]) -> WanStatus:
    """Map router/GetWANStatus including bridge-mode detection."""
    detected = _str(output.get("detectedWANType"))
    connection = output.get("wanConnection")
    connection = connection if isinstance(connection, dict) else {}
    wan_type = detected or _str(connection.get("wanType"))
    status = _str(output.get("wanStatus"))
    mode = NetworkMode.UNKNOWN
    if wan_type is not None:
        mode = (
            NetworkMode.BRIDGE if "bridge" in wan_type.lower() else NetworkMode.ROUTER
        )
    connected = None if status is None else status.lower() == "connected"
    return WanStatus(
        connected=connected,
        status=status.lower() if status else None,
        wan_type=wan_type,
        ip_address=_str(connection.get("ipAddress")),
        mode=mode,
    )


def _properties(device: Mapping[str, Any]) -> dict[str, str]:
    props: dict[str, str] = {}
    for prop in _dicts(device.get("properties")):
        name, value = _str(prop.get("name")), _str(prop.get("value"))
        if name and value:
            props[name] = value
    return props


def _connections(device: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return _dicts(device.get("connections"))


def _first_mac(device: Mapping[str, Any]) -> str | None:
    for iface in _dicts(device.get("knownInterfaces")):
        if mac := _str(iface.get("macAddress")):
            return mac.lower()
    macs = device.get("knownMACAddresses")
    if isinstance(macs, list) and macs and (mac := _str(macs[0])):
        return mac.lower()
    return None


def map_backhaul(output: Mapping[str, Any]) -> dict[str, Backhaul]:
    """Map GetBackhaulInfo keyed by node device id."""
    result: dict[str, Backhaul] = {}
    for item in _dicts(output.get("backhaulDevices")):
        device_id = _str(item.get("deviceUUID"))
        if device_id is None:
            continue
        wireless = item.get("wirelessConnectionInfo")
        wireless = wireless if isinstance(wireless, dict) else {}
        rssi = _num(wireless.get("stationRSSI"))
        if rssi is not None and not _RSSI_RANGE[0] <= rssi <= _RSSI_RANGE[1]:
            rssi = None
        speed = _num(item.get("speedMbps"))
        result[device_id] = Backhaul(
            connection_type=(_str(item.get("connectionType")) or "").lower() or None,
            speed_mbps=speed if speed else None,
            signal_dbm=int(rssi) if rssi is not None else None,
            parent_ip=_str(item.get("parentIPAddress")),
        )
    return result


def _node_name(props: Mapping[str, str], device: Mapping[str, Any], serial: str) -> str:
    name = props.get("userDeviceName") or _str(device.get("friendlyName"))
    if name:
        return name
    model = device.get("model")
    model_no = _str(model.get("modelNumber")) if isinstance(model, dict) else None
    return f"{model_no or 'Linksys'} {serial[-4:]}"


def map_devices(
    output: Mapping[str, Any],
    backhaul: Mapping[str, Backhaul],
    *,
    include_clients: bool,
    primary_serial: str | None = None,
) -> tuple[tuple[Node, ...], tuple[Client, ...]]:
    """Split GetDevices into mesh nodes and (optionally) clients.

    Nodes are devices carrying a ``nodeType`` (older firmware) or whose model
    device type is ``Infrastructure`` (MX2000 firmware 1.1.x). The primary is
    the ``Master`` node, else the node whose serial matches ``primary_serial``,
    else the one flagged ``isAuthority``.
    """
    devices = _dicts(output.get("devices"))
    nodes: list[Node] = []
    client_devices: list[Mapping[str, Any]] = []
    for device in devices:
        if _is_node(device):
            if node := _map_node(device, backhaul, primary_serial):
                nodes.append(node)
        else:
            client_devices.append(device)
    counts: dict[str, int] = {}
    for device in client_devices:
        # Same rule as _map_clients: a client belongs to its first connection.
        conns = _connections(device)
        if conns and (parent := _str(conns[0].get("parentDeviceID"))):
            counts[parent] = counts.get(parent, 0) + 1
    nodes = _distinct(nodes, primary_serial)
    nodes = _with_parents([_with_count(n, counts) for n in nodes])
    clients = _map_clients(client_devices) if include_clients else ()
    return tuple(nodes), clients


def _distinct(nodes: list[Node], primary_serial: str | None) -> list[Node]:
    """Keep one node per serial number and at most one primary node.

    The primary is the one the router itself identifies as, else the first.
    """
    unique = list({n.serial: n for n in reversed(nodes)}.values())[::-1]
    masters = [n.serial for n in unique if n.role is NodeRole.PRIMARY]
    if len(masters) <= 1:
        return unique
    primary = primary_serial if primary_serial in masters else masters[0]
    return [
        replace(n, role=NodeRole.CHILD)
        if n.role is NodeRole.PRIMARY and n.serial != primary
        else n
        for n in unique
    ]


def map_wireless_counts(output: Mapping[str, Any]) -> dict[str, int]:
    """Map GetNodesWirelessNetworkConnections to wireless clients per node.

    Bridge mode gives clients no parent node, but this action lists the Wi-Fi
    clients each node serves. Wired clients are not part of it.
    """
    counts: dict[str, int] = {}
    for item in _dicts(output.get("nodeWirelessConnections")):
        device_id = _str(item.get("deviceID"))
        if device_id is not None:
            counts[device_id] = len(_dicts(item.get("connections")))
    return counts


def with_client_counts(
    nodes: tuple[Node, ...], counts: Mapping[str, int] | None
) -> tuple[Node, ...]:
    """Replace each node's client count; None leaves them unknown."""
    return tuple(
        replace(n, client_count=None if counts is None else counts.get(n.device_id, 0))
        for n in nodes
    )


def _is_node(device: Mapping[str, Any]) -> bool:
    if _str(device.get("nodeType")) is not None:
        return True
    model = device.get("model")
    kind = _str(model.get("deviceType")) if isinstance(model, dict) else None
    return kind is not None and kind.lower() == "infrastructure"


def _role(
    device: Mapping[str, Any], serial: str, primary_serial: str | None
) -> NodeRole:
    node_type = (_str(device.get("nodeType")) or "").lower()
    if node_type == "master":
        return NodeRole.PRIMARY
    if node_type:
        return NodeRole.CHILD
    if primary_serial is not None:
        return NodeRole.PRIMARY if serial == primary_serial else NodeRole.CHILD
    return NodeRole.PRIMARY if device.get("isAuthority") is True else NodeRole.CHILD


def _with_parents(nodes: list[Node]) -> list[Node]:
    """Fill in the parent of child nodes that do not name one.

    The router usually leaves ``parentDeviceID`` empty for mesh nodes, so the
    uplink comes from the backhaul's ``parentIPAddress`` instead. When that
    address is not a known node (the primary's own address is often missing)
    the parent is the primary; so it is when there is no uplink data at all,
    since a node without a named uplink hangs off the primary.
    """
    by_ip = {n.ip_address: n for n in nodes if n.ip_address}
    primary = next((n for n in nodes if n.role is NodeRole.PRIMARY), None)
    resolved: list[Node] = []
    for node in nodes:
        parent = _parent_of(node, by_ip, primary)
        resolved.append(
            node if parent is None else replace(node, parent_device_id=parent)
        )
    return resolved


def _parent_of(
    node: Node, by_ip: Mapping[str, Node], primary: Node | None
) -> str | None:
    if node.role is not NodeRole.CHILD or not node.online:
        return None
    if node.parent_device_id is not None:
        return None
    parent_ip = node.backhaul.parent_ip if node.backhaul else None
    match = by_ip.get(parent_ip) if parent_ip else None
    if match is not None and match.device_id != node.device_id:
        return match.device_id
    return None if primary is None else primary.device_id


def _with_count(node: Node, counts: Mapping[str, int]) -> Node:
    return replace(node, client_count=counts.get(node.device_id, 0))


def _map_node(
    device: Mapping[str, Any],
    backhaul: Mapping[str, Backhaul],
    primary_serial: str | None,
) -> Node | None:
    unit = device.get("unit")
    unit = unit if isinstance(unit, dict) else {}
    model = device.get("model")
    model = model if isinstance(model, dict) else {}
    serial = _str(unit.get("serialNumber"))
    device_id = _str(device.get("deviceID"))
    if serial is None or device_id is None:
        return None
    props = _properties(device)
    conns = _connections(device)
    role = _role(device, serial, primary_serial)
    link = backhaul.get(device_id)
    return Node(
        device_id=device_id,
        serial=serial,
        name=_node_name(props, device, serial),
        model=_str(model.get("modelNumber")) or "Linksys",
        role=role,
        online=role is NodeRole.PRIMARY or bool(conns),
        firmware=_str(unit.get("firmwareVersion")),
        hardware=_str(model.get("hardwareVersion")),
        mac=_first_mac(device),
        ip_address=_str(conns[0].get("ipAddress")) if conns else None,
        ipv6_address=_str(conns[0].get("ipv6Address")) if conns else None,
        parent_device_id=_str(conns[0].get("parentDeviceID")) if conns else None,
        backhaul=link,
    )


def _map_clients(devices: Iterable[Mapping[str, Any]]) -> tuple[Client, ...]:
    clients: list[Client] = []
    for device in devices:
        mac = _first_mac(device)
        if mac is None:
            continue
        conns = _connections(device)
        props = _properties(device)
        name = props.get("userDeviceName") or _str(device.get("friendlyName")) or mac
        interface_types = [
            _str(i.get("interfaceType")) for i in _dicts(device.get("knownInterfaces"))
        ]
        clients.append(
            Client(
                mac=mac,
                name=name,
                connected=bool(conns),
                connection_type=next((t for t in interface_types if t), None),
                node_device_id=_str(conns[0].get("parentDeviceID")) if conns else None,
                ip_address=_str(conns[0].get("ipAddress")) if conns else None,
            )
        )
    return tuple(clients)


def map_firmware(output: Mapping[str, Any]) -> dict[str, FirmwareStatus]:
    """Map nodes/firmwareupdate/GetFirmwareUpdateStatus keyed by device id."""
    result: dict[str, FirmwareStatus] = {}
    for item in _dicts(output.get("firmwareUpdateStatus")):
        device_id = _str(item.get("deviceUUID"))
        if device_id is None:
            continue
        update = item.get("availableUpdate")
        version = (
            _str(update.get("firmwareVersion")) if isinstance(update, dict) else None
        )
        pending = item.get("pendingOperation")
        percent = (
            _num(pending.get("progressPercent")) if isinstance(pending, dict) else None
        )
        result[device_id] = FirmwareStatus(
            available_version=version,
            update_pending=isinstance(pending, dict),
            progress_percent=(
                None if percent is None else max(0, min(100, int(percent)))
            ),
            last_check=_timestamp(item.get("lastSuccessfulCheckTime")),
        )
    return result


def map_stats(output: Mapping[str, Any], now: datetime | None = None) -> SystemStats:
    """Map diagnostics/GetSystemStats; ``now`` anchors ``uptimeSeconds``."""
    uptime = _num(output.get("uptimeSeconds"))
    online_since = None
    if uptime is not None and 0 <= uptime <= _MAX_UPTIME_SECONDS:
        online_since = (now or datetime.now(UTC)) - timedelta(seconds=uptime)
    return SystemStats(
        cpu_load=_num(output.get("CPULoad")),
        memory_load=_num(output.get("MemoryLoad")),
        online_since=online_since,
    )


_KBPS_PER_MBPS = 1000
_SPEED_PENDING_CODES = frozenset({"notavailable", "unavailable"})


def map_channel_scan(output: Mapping[str, Any]) -> bool | None:
    """Map nodes/setup/GetSelectedChannels to "is a channel scan running"."""
    running = output.get("isRunning")
    return running if isinstance(running, bool) else None


def _radio_channels(value: object) -> tuple[RadioChannel, ...]:
    """Map the radios of one node; an unknown band or channel is left out.

    Radios are told apart by band and order. The router's ``radioID`` is not
    used: an MR7350 names its only 5 GHz radio ``RADIO_5GHz_2``.
    """
    radios: list[RadioChannel] = []
    seen: dict[str, int] = {}
    for item in _dicts(value)[:_MAX_RADIOS]:
        band = _str(item.get("band"))
        if band not in WIFI_BANDS:
            continue
        # Counted before the channel is checked, so a radio that reports no
        # channel for a moment does not shift the next radio of its band.
        seen[band] = seen.get(band, 0) + 1
        number = _num(item.get("channel"))
        # Zero means "automatic", which is a setting and not a channel in use.
        if number is None or not number.is_integer():
            continue
        if 1 <= number <= _MAX_CHANNEL:
            radios.append(RadioChannel(band, int(number), seen[band]))
    return tuple(radios)


def map_selected_channels(
    output: Mapping[str, Any],
) -> dict[str, tuple[RadioChannel, ...]]:
    """Map nodes/setup/GetSelectedChannels to the channels in use per node."""
    result: dict[str, tuple[RadioChannel, ...]] = {}
    for item in _dicts(output.get("selectedChannels")):
        device_id = _str(item.get("deviceID"))
        if device_id is not None:
            result[device_id] = _radio_channels(item.get("channels"))
    return result


def with_channels(
    nodes: tuple[Node, ...], channels: Mapping[str, tuple[RadioChannel, ...]]
) -> tuple[Node, ...]:
    """Add the channels in use to each node; a node not listed keeps none."""
    return tuple(replace(n, channels=channels.get(n.device_id, ())) for n in nodes)


def _mac_tail(value: object) -> str | None:
    """Return a MAC address without its first byte, or None when malformed.

    A node derives the address of a radio from its own by changing the first
    byte (the "locally administered" bit), so only the rest identifies it.
    """
    mac = (_str(value) or "").lower()
    return mac[3:] if _MAC_RE.fullmatch(mac) else None


def _node_macs(device: Mapping[str, Any]) -> list[object]:
    macs = device.get("knownMACAddresses")
    return [
        *(i.get("macAddress") for i in _dicts(device.get("knownInterfaces"))),
        *(macs[:_MAX_ITEMS] if isinstance(macs, list) else []),
    ]


def _band_of(channel: float | None) -> str | None:
    """Return the band of a channel number on a mesh without 6 GHz radios."""
    if channel is None or not channel.is_integer():
        return None
    if 1 <= channel <= _MAX_CHANNEL_2_4:
        return BAND_2_4_GHZ
    if _CHANNELS_5[0] <= channel <= _CHANNELS_5[1]:
        return BAND_5_GHZ
    return None


def map_heard_channels(
    output: Mapping[str, Any], devices: Mapping[str, Any]
) -> dict[str, tuple[RadioChannel, ...]]:
    """Map GetNodeNeighborInfo to the channels each node is heard on.

    ``devices`` is the GetDevices answer, which tells whose address was heard.
    A band heard on two channels is left out: one of them is out of date, or
    the node has two radios that cannot be told apart.
    """
    owners = {
        tail: device_id
        for device in _dicts(devices.get("devices"))
        if _is_node(device) and (device_id := _str(device.get("deviceID")))
        for mac in _node_macs(device)
        if (tail := _mac_tail(mac))
    }
    heard: dict[str, dict[str, set[int]]] = {}
    for witness in _dicts(output.get("nodeNeighborDevices")):
        for item in _dicts(witness.get("neighborNodes")):
            owner = owners.get(_mac_tail(item.get("macAddress")) or "")
            number = _num(item.get("channel"))
            band = _band_of(number)
            if owner is not None and number is not None and band is not None:
                heard.setdefault(owner, {}).setdefault(band, set()).add(int(number))
    return {
        owner: tuple(
            RadioChannel(band, *bands[band])
            for band in (BAND_2_4_GHZ, BAND_5_GHZ)
            if len(bands.get(band, ())) == 1
        )
        for owner, bands in heard.items()
    }


def with_heard_channels(
    nodes: tuple[Node, ...], heard: Mapping[str, tuple[RadioChannel, ...]]
) -> tuple[Node, ...]:
    """Add the heard channels to each online node that reports none itself.

    The neighbour scan names no band, and 6 GHz channels use the same numbers
    as the others, so nothing is added on a mesh with a 6 GHz radio.
    """
    if any(r.band == BAND_6_GHZ for n in nodes for r in n.channels):
        return nodes
    return tuple(
        n
        if n.channels or not n.online
        else replace(n, heard_channels=heard.get(n.device_id, ()))
        for n in nodes
    )


def _timestamp(value: object) -> datetime | None:
    text = _str(value)
    if text is None:
        return None
    try:
        parsed = datetime.fromisoformat(text)
        # Near year 1 or 9999 a time zone can push the date out of range.
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).astimezone(UTC)
    except ValueError, OverflowError:
        return None


def _mbps(value: object) -> float | None:
    kbps = _num(value)
    return None if kbps is None else round(kbps / _KBPS_PER_MBPS, 2)


def _speed_item(item: Mapping[str, Any]) -> tuple[SpeedTestResult, bool] | None:
    """Map one health-check item; the flag is True while the test is running."""
    body = item.get("speedTestResult")
    if not isinstance(body, dict):
        return None
    code = _str(body.get("exitCode")) or "Unknown"
    result_id = _num(body.get("resultID"))
    latency = _num(body.get("latency", body.get("latencyMs")))
    result = SpeedTestResult(
        result_id=None if result_id is None else int(result_id),
        timestamp=_timestamp(item.get("timestamp")),
        exit_code=code,
        download_mbps=_mbps(body.get("downloadBandwidth")),
        upload_mbps=_mbps(body.get("uploadBandwidth")),
        latency_ms=latency,
        server_id=_str(body.get("serverID")),
    )
    return result, code.lower() in _SPEED_PENDING_CODES


def map_speed_test(
    status: Mapping[str, Any] | None, results: Mapping[str, Any] | None
) -> SpeedTestState | None:
    """Combine GetHealthCheckStatus and GetHealthCheckResults.

    The hub reports a running test with an exit code of ``NotAvailable`` and
    partly filled numbers. The newest item that is not pending is the latest
    finished test. Returns None when neither answer was usable.
    """
    if status is None and results is None:
        return None
    running = False
    if status is not None and (item := _speed_item(status)) is not None:
        running = item[1]
    latest: SpeedTestResult | None = None
    for raw in _dicts((results or {}).get("healthCheckResults")):
        mapped = _speed_item(raw)
        if mapped is None or mapped[1]:
            continue
        candidate = mapped[0]
        if latest is None or (candidate.result_id or 0) >= (latest.result_id or 0):
            latest = candidate
    return SpeedTestState(running=running, latest=latest)


def _link(value: object) -> str | None:
    """Normalise a port link word such as ``1Gbps`` or ``None`` to a state."""
    text = _str(value)
    if text is None:
        return None
    # The state is a translation key, which cannot contain a dot (2.5Gbps).
    key = text.lower().replace(" ", "").replace(".", "_")
    if key == "none":
        return "no_link"
    return key if key in LINK_STATES else LINK_OTHER


def map_ethernet_ports(output: Mapping[str, Any]) -> EthernetPorts | None:
    """Map router/GetEthernetPortConnections; None when no port is reported."""
    raw = output.get("lanPortConnections")
    lan = tuple(
        _link(item) or LINK_OTHER
        for item in (raw[:_MAX_PORTS] if isinstance(raw, list) else [])
    )
    wan = _link(output.get("wanPortConnection"))
    if wan is None and not lan:
        return None
    return EthernetPorts(wan=wan, lan=lan)


def map_flag(output: Mapping[str, Any], key: str) -> bool | None:
    """Return a boolean setting such as ``isGuestNetworkEnabled``, else None."""
    value = output.get(key)
    return value if isinstance(value, bool) else None


def map_dfs(output: Mapping[str, Any]) -> tuple[bool | None, bool | None]:
    """Map wirelessap/GetDFSSettings to (supported, enabled).

    ``isDFSEnabled`` only counts when the router says DFS is supported.
    """
    supported = map_flag(output, "isDFSSupported")
    enabled = map_flag(output, "isDFSEnabled") if supported else None
    return supported, enabled


def with_upnp_flags(settings: HubSettings, output: Mapping[str, Any]) -> HubSettings:
    """Add the extra UPnP flags of GetUPnPSettings to the hub settings."""
    return replace(
        settings,
        upnp_users_can_configure=map_flag(output, "canUsersConfigure"),
        upnp_users_can_disable_wan=map_flag(output, "canUsersDisableWANAccess"),
    )

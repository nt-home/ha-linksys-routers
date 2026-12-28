"""Adapter implementing the hub port on top of the JNAP transport."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from ..domain.errors import (
    AccountLockedError,
    CannotConnectError,
    InvalidAuthError,
    LinksysError,
    NotPrimaryNodeError,
    UnknownActionError,
    UnsupportedDeviceError,
)
from ..domain.models import (
    EthernetPorts,
    FastSnapshot,
    FirmwareStatus,
    HubIdentity,
    HubSettings,
    NetworkMode,
    Node,
    NodeRole,
    SlowSnapshot,
    SpeedTestState,
    SystemStats,
    WanStatus,
)
from . import mapper
from .transport import (
    JNAP_BASE,
    RESULT_UNKNOWN_ACTION,
    JnapAction,
    JnapResponse,
    JnapTransport,
    raise_for_result,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

_LOGGER = logging.getLogger(__name__)

ACTION_DEVICE_INFO = f"{JNAP_BASE}core/GetDeviceInfo"
ACTION_DEVICE_MODE = f"{JNAP_BASE}nodes/smartmode/GetDeviceMode"
ACTION_GET_DEVICES = f"{JNAP_BASE}devicelist/GetDevices"
ACTION_WAN_STATUS = f"{JNAP_BASE}router/GetWANStatus"
ACTION_BACKHAUL = f"{JNAP_BASE}nodes/diagnostics/GetBackhaulInfo"
ACTION_NEIGHBORS = f"{JNAP_BASE}nodes/diagnostics/GetNodeNeighborInfo"
ACTION_WIRELESS_CONNECTIONS = (
    f"{JNAP_BASE}nodes/networkconnections/GetNodesWirelessNetworkConnections"
)
ACTION_FIRMWARE = f"{JNAP_BASE}nodes/firmwareupdate/GetFirmwareUpdateStatus"
ACTION_SYSTEM_STATS = f"{JNAP_BASE}diagnostics/GetSystemStats"
ACTION_CHANNEL_SCAN_STATUS = f"{JNAP_BASE}nodes/setup/GetSelectedChannels"
ACTION_CHANNEL_SCAN_START = f"{JNAP_BASE}nodes/setup/StartAutoChannelSelection"
ACTION_SPEED_STATUS = f"{JNAP_BASE}healthcheck/GetHealthCheckStatus"
ACTION_SPEED_RESULTS = f"{JNAP_BASE}healthcheck/GetHealthCheckResults"
ACTION_SPEED_START = f"{JNAP_BASE}healthcheck/RunHealthCheck"
SPEED_TEST_MODULE = "SpeedTest"
SPEED_RESULTS_REQUEST = {
    "healthCheckModule": SPEED_TEST_MODULE,
    "includeModuleResults": True,
    "lastNumberOfResults": 5,
}
ACTION_ETHERNET_PORTS = f"{JNAP_BASE}router/GetEthernetPortConnections"
ACTION_GUEST_SETTINGS = f"{JNAP_BASE}guestnetwork/GetGuestRadioSettings"
ACTION_UPNP_SETTINGS = f"{JNAP_BASE}routerupnp/GetUPnPSettings"
ACTION_UPNP_SET = f"{JNAP_BASE}routerupnp/SetUPnPSettings"
ACTION_DFS_SETTINGS = f"{JNAP_BASE}wirelessap/GetDFSSettings"
ACTION_DFS_SET = f"{JNAP_BASE}wirelessap/SetDFSSettings"
# Services that must be advertised before the optional reads above are sent.
SERVICE_ROUTER = "router/Router"
SERVICE_DIAGNOSTICS = "nodes/diagnostics/Diagnostics"
SERVICE_GUEST = "guestnetwork/GuestNetwork"
SERVICE_UPNP = "routerupnp/RouterUPnP"
SERVICE_DFS = "wirelessap/DynamicFrequencySelection"
ACTION_FIRMWARE_UPDATE = f"{JNAP_BASE}nodes/firmwareupdate/UpdateFirmwareNow"
ACTION_REBOOT = f"{JNAP_BASE}core/Reboot"
ACTION_REBOOT_NODE = f"{JNAP_BASE}core/Reboot2"


class LinksysClient:
    """Talk to one Linksys primary node and map answers to domain models."""

    def __init__(self, transport: JnapTransport) -> None:
        """Create the adapter around a transport."""
        self._transport = transport
        # Optional reads the router answered with an unknown-action result.
        self._unsupported: set[str] = set()

    def _optional(
        self, identity: HubIdentity, action: str, service: str
    ) -> JnapAction | None:
        """Return an optional read when the router advertises it and knows it."""
        if action in self._unsupported or not identity.offers(service):
            return None
        return JnapAction(action)

    def _optional_output(
        self, action: str, response: JnapResponse | None
    ) -> Mapping[str, Any] | None:
        """Return the output of an optional read, remembering an unknown action."""
        if response is None:
            return None
        if response.result == RESULT_UNKNOWN_ACTION:
            self._unsupported.add(action)
        return response.output if response.ok else None

    async def async_get_identity(self) -> HubIdentity:
        """Return the hub identity; raises when the host is not a primary node."""
        output = await self._transport.async_call(
            ACTION_DEVICE_INFO, authenticated=False
        )
        identity = mapper.map_identity(output)
        if identity is None:
            raise UnsupportedDeviceError
        try:
            mode = await self._transport.async_call(
                ACTION_DEVICE_MODE, authenticated=False
            )
        except UnknownActionError, InvalidAuthError:
            return identity
        except LinksysError:
            _LOGGER.debug("GetDeviceMode unavailable")
            return identity
        if not mapper.is_primary_mode(mode):
            raise NotPrimaryNodeError
        return identity

    async def async_validate_credentials(self) -> None:
        """Check the admin credentials with an authenticated action.

        Sent as a transaction, like every refresh: some firmware answers a
        standalone call with a generic error. Only authentication and lock
        results are fatal here; the node fetch reports any other problem.
        """
        responses = await self._transport.async_transaction(
            [JnapAction(ACTION_GET_DEVICES, {"sinceRevision": 0})]
        )
        _raise_if_fatal(responses[0])

    async def async_fetch_fast(self, identity: HubIdentity) -> FastSnapshot:
        """Fetch WAN status, nodes, clients and activity in one transaction."""
        ports_action = self._optional(identity, ACTION_ETHERNET_PORTS, SERVICE_ROUTER)
        actions = [
            # The hub authenticates a transaction by its first action, and
            # GetWANStatus is public: keep an authenticated action first.
            JnapAction(ACTION_GET_DEVICES, {"sinceRevision": 0}),
            JnapAction(ACTION_BACKHAUL),
            JnapAction(ACTION_WAN_STATUS),
            JnapAction(ACTION_CHANNEL_SCAN_STATUS),
            JnapAction(ACTION_SPEED_STATUS),
            JnapAction(ACTION_SPEED_RESULTS, SPEED_RESULTS_REQUEST),
        ]
        if ports_action is not None:
            actions.append(ports_action)
        responses = await self._transport.async_transaction(actions)
        devices_resp, backhaul_resp, wan_resp, scan_resp, speed_resp, results_resp = (
            responses[:6]
        )
        for response in responses:
            _raise_if_fatal(response)
        wan = _wan_or_unknown(wan_resp)
        backhaul = mapper.map_backhaul(backhaul_resp.output) if backhaul_resp.ok else {}
        if not devices_resp.ok:
            # An empty list would look like every child node leaving the mesh.
            raise CannotConnectError(
                f"the device list was refused ({devices_resp.result})"
            )
        nodes, clients = mapper.map_devices(
            devices_resp.output,
            backhaul,
            include_clients=wan.mode is NetworkMode.ROUTER,
            primary_serial=identity.serial,
        )
        if not any(n.role is NodeRole.PRIMARY for n in nodes):
            nodes = (_fallback_primary(identity), *nodes)
        if wan.mode is NetworkMode.BRIDGE:
            nodes = await self._bridge_client_counts(nodes)
        if scan_resp.ok:
            nodes = mapper.with_channels(
                nodes, mapper.map_selected_channels(scan_resp.output)
            )
            if mapper.map_channel_scan(scan_resp.output) is False:
                nodes = await self._heard_channels(identity, nodes, devices_resp.output)
        return FastSnapshot(
            wan=wan,
            nodes=nodes,
            clients=clients,
            channel_scan_running=(
                mapper.map_channel_scan(scan_resp.output) if scan_resp.ok else None
            ),
            speed_test=_speed_state(speed_resp, results_resp),
            ports=self._ports(responses[6] if ports_action else None),
        )

    def _ports(self, response: JnapResponse | None) -> EthernetPorts | None:
        output = self._optional_output(ACTION_ETHERNET_PORTS, response)
        return None if output is None else mapper.map_ethernet_ports(output)

    async def _bridge_client_counts(self, nodes: tuple[Node, ...]) -> tuple[Node, ...]:
        """Count Wi-Fi clients per node; the bridge device list has no parents."""
        try:
            output = await self._transport.async_call(ACTION_WIRELESS_CONNECTIONS)
        except LinksysError:
            _LOGGER.debug("Per-node client counts are unavailable in bridge mode")
            return mapper.with_client_counts(nodes, None)
        return mapper.with_client_counts(nodes, mapper.map_wireless_counts(output))

    async def _heard_channels(
        self, identity: HubIdentity, nodes: tuple[Node, ...], devices: Mapping[str, Any]
    ) -> tuple[Node, ...]:
        """Look up online nodes missing from the channel list in the neighbour scan.

        Sent on its own and only when needed: the router aborts the rest of a
        transaction after an action it refuses.
        """
        action = self._optional(identity, ACTION_NEIGHBORS, SERVICE_DIAGNOSTICS)
        if action is None or all(n.channels or not n.online for n in nodes):
            return nodes
        try:
            output = await self._transport.async_call(action.action)
        except UnknownActionError:
            self._unsupported.add(action.action)
            return nodes
        except LinksysError:
            _LOGGER.debug("The neighbour scan is unavailable")
            return nodes
        return mapper.with_heard_channels(
            nodes, mapper.map_heard_channels(output, devices)
        )

    async def async_fetch_slow(self, identity: HubIdentity) -> SlowSnapshot:
        """Fetch firmware status, system statistics and hub settings."""
        guest_action = self._optional(identity, ACTION_GUEST_SETTINGS, SERVICE_GUEST)
        upnp_action = self._optional(identity, ACTION_UPNP_SETTINGS, SERVICE_UPNP)
        dfs_action = self._optional(identity, ACTION_DFS_SETTINGS, SERVICE_DFS)
        optional = [a for a in (guest_action, upnp_action, dfs_action) if a is not None]
        responses = await self._transport.async_transaction(
            [JnapAction(ACTION_FIRMWARE), JnapAction(ACTION_SYSTEM_STATS), *optional]
        )
        for response in responses:
            _raise_if_fatal(response)
        firmware_resp, stats_resp = responses[:2]
        extra = iter(responses[2:])
        guest_resp = next(extra) if guest_action else None
        upnp_resp = next(extra) if upnp_action else None
        dfs_resp = next(extra) if dfs_action else None
        firmware: Mapping[str, FirmwareStatus] | None = (
            mapper.map_firmware(firmware_resp.output) if firmware_resp.ok else None
        )
        stats = (
            mapper.map_stats(stats_resp.output, datetime.now(UTC))
            if stats_resp.ok
            else SystemStats()
        )
        return SlowSnapshot(
            firmware=firmware,
            stats=stats,
            settings=self._settings(guest_resp, upnp_resp, dfs_resp),
        )

    def _settings(
        self,
        guest: JnapResponse | None,
        upnp: JnapResponse | None,
        dfs: JnapResponse | None,
    ) -> HubSettings | None:
        guest_out = self._optional_output(ACTION_GUEST_SETTINGS, guest)
        upnp_out = self._optional_output(ACTION_UPNP_SETTINGS, upnp)
        dfs_out = self._optional_output(ACTION_DFS_SETTINGS, dfs)
        dfs_supported, dfs_enabled = (
            (None, None) if dfs_out is None else mapper.map_dfs(dfs_out)
        )
        settings = HubSettings(
            guest_enabled=(
                None
                if guest_out is None
                else mapper.map_flag(guest_out, "isGuestNetworkEnabled")
            ),
            upnp_enabled=(
                None if upnp_out is None else mapper.map_flag(upnp_out, "isUPnPEnabled")
            ),
            dfs_supported=dfs_supported,
            dfs_enabled=dfs_enabled,
        )
        if upnp_out is not None:
            settings = mapper.with_upnp_flags(settings, upnp_out)
        if all(
            value is None
            for value in (
                settings.guest_enabled,
                settings.upnp_enabled,
                settings.dfs_supported,
            )
        ):
            return None
        return settings

    async def async_reboot(self, node: Node) -> None:
        """Reboot a node; a dropped connection means the reboot started."""
        try:
            await self._reboot(node)
        except CannotConnectError:
            _LOGGER.debug("Connection dropped while rebooting; treating as success")

    async def async_update_firmware(self) -> None:
        """Install the available firmware; the router updates every node."""
        await self._transport.async_call(ACTION_FIRMWARE_UPDATE, {"onlyCheck": False})

    async def async_check_firmware(self) -> None:
        """Ask the router to look for new firmware; nothing is installed."""
        await self._transport.async_call(ACTION_FIRMWARE_UPDATE, {"onlyCheck": True})

    async def async_set_upnp(self, enabled: bool) -> None:
        """Switch UPnP, sending back the router's other two UPnP flags.

        The router wants all three flags in one write, so they are read again
        just before, not taken from the last refresh.
        """
        current = await self._transport.async_call(ACTION_UPNP_SETTINGS)
        configure = mapper.map_flag(current, "canUsersConfigure")
        disable_wan = mapper.map_flag(current, "canUsersDisableWANAccess")
        if configure is None or disable_wan is None:
            # Never guess a flag that controls what users may change.
            raise UnknownActionError("IncompleteUPnPSettings")
        await self._transport.async_call(
            ACTION_UPNP_SET,
            {
                "isUPnPEnabled": enabled,
                "canUsersConfigure": configure,
                "canUsersDisableWANAccess": disable_wan,
            },
        )

    async def async_set_dfs(self, enabled: bool) -> None:
        """Switch DFS channels on or off."""
        await self._transport.async_call(ACTION_DFS_SET, {"isDFSEnabled": enabled})

    async def async_start_channel_scan(self) -> None:
        """Start Channel Finder (auto channel selection) on the mesh."""
        await self._transport.async_call(ACTION_CHANNEL_SCAN_START)

    async def async_start_speed_test(self) -> None:
        """Start a speed check from the hub."""
        await self._transport.async_call(
            ACTION_SPEED_START, {"runHealthCheckModule": SPEED_TEST_MODULE}
        )

    async def _reboot(self, node: Node) -> None:
        """Send the reboot to the hub; a child is named by its device id.

        Credentials only ever go to the configured hub: a firmware without
        ``core/Reboot2`` raises UnknownActionError instead of contacting the
        address the hub reports for the child.
        """
        if node.role is NodeRole.PRIMARY:
            await self._transport.async_call(ACTION_REBOOT)
            return
        await self._transport.async_call(
            ACTION_REBOOT_NODE, {"deviceUUID": node.device_id}
        )


def _raise_if_fatal(response: JnapResponse) -> None:
    """Raise for auth/lock results; tolerate unsupported or failing actions."""
    if response.ok:
        return
    try:
        raise_for_result(response.result)
    except UnknownActionError, NotPrimaryNodeError:
        return
    except InvalidAuthError, AccountLockedError:
        raise
    except LinksysError:
        _LOGGER.debug("Action failed with result %s", response.result)


def _speed_state(status: JnapResponse, results: JnapResponse) -> SpeedTestState | None:
    return mapper.map_speed_test(
        status.output if status.ok else None, results.output if results.ok else None
    )


def _wan_or_unknown(response: JnapResponse) -> WanStatus:
    if response.ok:
        return mapper.map_wan(response.output)
    return WanStatus(
        connected=None,
        status=None,
        wan_type=None,
        ip_address=None,
        mode=NetworkMode.UNKNOWN,
    )


def _fallback_primary(identity: HubIdentity) -> Node:
    return Node(
        device_id=identity.serial,
        serial=identity.serial,
        name=f"{identity.model} {identity.serial[-4:]}",
        model=identity.model,
        role=NodeRole.PRIMARY,
        online=True,
        firmware=identity.firmware,
        hardware=identity.hardware,
    )

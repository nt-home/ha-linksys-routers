"""Debounced detection of automation events from consecutive snapshots."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from typing import TYPE_CHECKING

from ..domain.models import NetworkMode, NodeRole

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from datetime import datetime

    from ..domain.models import HubSnapshot, RadioChannel, SpeedTestResult

    type _Channels = dict[str, tuple[RadioChannel, ...]]

DEBOUNCE_REFRESHES = 2
ABSENT_LIMIT = 3
# A requested channel scan that is never seen running (the router did not
# answer meanwhile, or it was very quick) counts as over after this long.
SCAN_UNSEEN_SECONDS = 120.0
# A node that reboots leaves the device list for minutes. It is only removed
# from Home Assistant (which drops its Activity history) after being gone this
# long, however fast the refreshes run.
ABSENT_REMOVE_SECONDS = 900.0
# Uptime is sampled with request latency; a shift below this is jitter.
ONLINE_SINCE_TOLERANCE = timedelta(seconds=120)


def stable_online_since(
    previous: datetime | None, current: datetime | None
) -> datetime | None:
    """Keep the previous boot time while the new one only differs by jitter."""
    if previous is None or current is None:
        return current
    return previous if abs(current - previous) <= ONLINE_SINCE_TOLERANCE else current


class EventType(StrEnum):
    """Event types exposed to automations."""

    WAN_CONNECTED = "wan_connected"
    WAN_DISCONNECTED = "wan_disconnected"
    NODE_ONLINE = "node_online"
    NODE_OFFLINE = "node_offline"
    NODE_REBOOTED = "node_rebooted"
    WAN_IP_CHANGED = "wan_ip_changed"
    NODE_ADDED = "node_added"
    NODE_REMOVED = "node_removed"
    FIRMWARE_UPDATE_AVAILABLE = "firmware_update_available"
    MODE_CHANGED = "mode_changed"
    AUTHENTICATION_FAILED = "authentication_failed"
    CLIENT_JOINED = "client_joined"
    CLIENT_LEFT = "client_left"
    CHANNEL_SCAN_REQUESTED = "channel_scan_requested"
    CHANNEL_SCAN_STARTED = "channel_scan_started"
    CHANNEL_SCAN_COMPLETED = "channel_scan_completed"
    CHANNELS_SELECTED = "channels_selected"
    SPEED_TEST_REQUESTED = "speed_test_requested"
    SPEED_TEST_STARTED = "speed_test_started"
    SPEED_TEST_COMPLETED = "speed_test_completed"
    SPEED_TEST_FAILED = "speed_test_failed"
    NODE_REBOOT_REQUESTED = "node_reboot_requested"
    NODE_BACKHAUL_CHANGED = "node_backhaul_changed"
    NODE_FIRMWARE_UPDATED = "node_firmware_updated"
    FIRMWARE_UPDATE_REQUESTED = "firmware_update_requested"
    FIRMWARE_UPDATE_STARTED = "firmware_update_started"
    FIRMWARE_CHECK_REQUESTED = "firmware_check_requested"
    FIRMWARE_CHECK_COMPLETED = "firmware_check_completed"
    UPNP_CHANGED = "upnp_changed"
    DFS_CHANGED = "dfs_changed"
    GUEST_WIFI_CHANGED = "guest_wifi_changed"
    SETTING_CHANGE_REQUESTED = "setting_change_requested"


# Events about one node belong on that node's device page (Activity card).
NODE_SCOPED_EVENT_TYPES: frozenset[EventType] = frozenset(
    {
        EventType.NODE_ONLINE,
        EventType.NODE_OFFLINE,
        EventType.NODE_REBOOTED,
        EventType.NODE_REBOOT_REQUESTED,
        EventType.NODE_ADDED,
        EventType.NODE_BACKHAUL_CHANGED,
        EventType.NODE_FIRMWARE_UPDATED,
        EventType.FIRMWARE_UPDATE_AVAILABLE,
        EventType.FIRMWARE_UPDATE_REQUESTED,
        EventType.FIRMWARE_UPDATE_STARTED,
        EventType.CLIENT_JOINED,
        EventType.CLIENT_LEFT,
    }
)

CLIENT_EVENT_TYPES: list[str] = [
    EventType.CLIENT_JOINED.value,
    EventType.CLIENT_LEFT.value,
]
HUB_EVENT_TYPES: list[str] = [
    e.value for e in EventType if e.value not in CLIENT_EVENT_TYPES
]
EVENT_TYPES: list[str] = [e.value for e in EventType]


@dataclass(frozen=True, slots=True)
class LinksysEvent:
    """One detected event."""

    type: EventType
    node_name: str | None = None
    node_serial: str | None = None
    detail: str | None = None
    client_name: str | None = None
    client_mac: str | None = None
    data: Mapping[str, float | int | str] | None = None


class _Debounced[T]:
    """Track a value that must be seen repeatedly before it counts as changed."""

    def __init__(self, required: int) -> None:
        self._required = required
        self.confirmed: T | None = None
        self._seen = False
        self._pending: T | None = None
        self._count = 0

    @property
    def idle_absent(self) -> bool:
        """Return True when the value is confirmed None with nothing pending."""
        return self.confirmed is None and self._pending is None

    def observe(self, value: T) -> bool:
        """Record an observation and return True when the value changed."""
        if not self._seen:
            self._seen = True
            self.confirmed = value
            return False
        if value == self.confirmed:
            self._pending, self._count = None, 0
            return False
        if value == self._pending:
            self._count += 1
        else:
            self._pending, self._count = value, 1
        if self._count >= self._required:
            self.confirmed = value
            self._pending, self._count = None, 0
            return True
        return False


class EventDetector:
    """Compare snapshots and emit events; never replays the initial state."""

    def __init__(
        self,
        debounce: int = DEBOUNCE_REFRESHES,
        *,
        track_clients: bool = False,
        absent_seconds: float = 0.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Create a detector; client join and leave events are opt-in.

        A node is removed after ``ABSENT_LIMIT`` absent refreshes that also
        span at least ``absent_seconds`` on ``clock``.
        """
        self._debounce = debounce
        self._absent_seconds = absent_seconds
        self._clock = clock
        self._absent_since: dict[str, float] = {}
        self._names: dict[str, str] = {}
        self._check_latest: datetime | None = None
        self._flags: dict[str, bool | None] = {}
        self._track_clients = track_clients
        self._attached: dict[str, _Debounced[str | None]] = {}
        self._clients_seen = False
        self._labels: dict[str, tuple[str, str]] = {}
        self._baseline = False
        self._wan = _Debounced[bool](debounce)
        self._mode = _Debounced[NetworkMode](debounce)
        self._online: dict[str, _Debounced[bool]] = {}
        self._wan_ip: str | None = None
        self._boot: datetime | None = None
        self._known: set[str] = set()
        self._absent: dict[str, int] = {}
        self._firmware: dict[str, str | None] = {}
        self._installed: dict[str, str] = {}
        self._pending: dict[str, bool] = {}
        self._uplink: dict[str, _Debounced[tuple[str | None, str | None]]] = {}
        self._scan_running: bool | None = None
        # Channels per node serial: as last read while idle, as they were before
        # the scan being followed (None: no scan), and as last read after it.
        self._channels: _Channels = {}
        self._channels_before: _Channels | None = None
        self._channels_after: _Channels | None = None
        self._scan_requested_at: float | None = None
        self._speed_running: bool | None = None
        self._speed_id: int | None = None
        # Refreshes left for the result of a finished speed check to appear.
        self._speed_result_due = 0

    def update(self, snapshot: HubSnapshot) -> tuple[list[LinksysEvent], list[str]]:
        """Return detected events and serials that should be removed."""
        events: list[LinksysEvent] = []
        self._wan_events(snapshot, events)
        self._wan_ip_events(snapshot, events)
        self._mode_events(snapshot, events)
        self._reboot_events(snapshot, events)
        removed = self._node_events(snapshot, events)
        self._firmware_events(snapshot, events)
        self._check_events(snapshot, events)
        self._setting_events(snapshot, events)
        self._installed_events(snapshot, events)
        self._uplink_events(snapshot, events)
        self._activity_events(snapshot, events)
        self._channel_events(snapshot, events)
        if self._track_clients:
            self._client_events(snapshot, events)
        self._baseline = True
        return events, removed

    def _wan_events(self, snapshot: HubSnapshot, events: list[LinksysEvent]) -> None:
        connected = snapshot.wan.connected
        if connected is None:
            return
        if self._wan.observe(connected):
            kind = EventType.WAN_CONNECTED if connected else EventType.WAN_DISCONNECTED
            events.append(LinksysEvent(kind))

    def _wan_ip_events(self, snapshot: HubSnapshot, events: list[LinksysEvent]) -> None:
        address = snapshot.wan.ip_address
        if address is None:
            return
        if self._baseline and self._wan_ip is not None and address != self._wan_ip:
            events.append(LinksysEvent(EventType.WAN_IP_CHANGED, detail=address))
        self._wan_ip = address

    def _reboot_events(self, snapshot: HubSnapshot, events: list[LinksysEvent]) -> None:
        """Detect a restart of the primary node from its boot time moving later."""
        boot = snapshot.stats.online_since
        if boot is None:
            return
        previous = self._boot
        if (
            self._baseline
            and previous is not None
            and boot - previous > ONLINE_SINCE_TOLERANCE
        ):
            primary = snapshot.primary
            events.append(
                LinksysEvent(
                    EventType.NODE_REBOOTED,
                    primary.name if primary else None,
                    primary.serial if primary else None,
                    detail=boot.isoformat(),
                )
            )
        self._boot = boot

    def _mode_events(self, snapshot: HubSnapshot, events: list[LinksysEvent]) -> None:
        if snapshot.mode is NetworkMode.UNKNOWN:
            return
        if self._mode.observe(snapshot.mode):
            events.append(
                LinksysEvent(EventType.MODE_CHANGED, detail=snapshot.mode.value)
            )

    @property
    def known_nodes(self) -> frozenset[str]:
        """Return the serials followed now, including nodes away for a while."""
        return frozenset(self._known)

    def _node_events(
        self, snapshot: HubSnapshot, events: list[LinksysEvent]
    ) -> list[str]:
        current = {n.serial: n for n in snapshot.nodes}
        for serial, node in current.items():
            self._absent.pop(serial, None)
            self._absent_since.pop(serial, None)
            self._names[serial] = node.name
            tracker = self._online.setdefault(serial, _Debounced[bool](self._debounce))
            if tracker.observe(node.online):
                kind = EventType.NODE_ONLINE if node.online else EventType.NODE_OFFLINE
                events.append(LinksysEvent(kind, node.name, serial))
            if self._baseline and serial not in self._known:
                events.append(LinksysEvent(EventType.NODE_ADDED, node.name, serial))
        self._known |= set(current)
        removed: list[str] = []
        now = self._clock()
        for serial in sorted(self._known - set(current)):
            self._absent[serial] = self._absent.get(serial, 0) + 1
            since = self._absent_since.setdefault(serial, now)
            # A rebooting node drops out of the device list instead of
            # showing as offline, so being absent counts as being offline.
            absent_tracker = self._online.get(serial)
            if absent_tracker is not None and absent_tracker.observe(False):
                events.append(
                    LinksysEvent(
                        EventType.NODE_OFFLINE, self._names.get(serial), serial
                    )
                )
            if (
                self._absent[serial] >= ABSENT_LIMIT
                and now - since >= self._absent_seconds
            ):
                removed.append(serial)
                events.append(
                    LinksysEvent(
                        EventType.NODE_REMOVED, self._names.get(serial), serial
                    )
                )
        for serial in removed:
            self._known.discard(serial)
            self._absent.pop(serial, None)
            self._absent_since.pop(serial, None)
            self._names.pop(serial, None)
            self._online.pop(serial, None)
            self._firmware.pop(serial, None)
            self._installed.pop(serial, None)
            self._pending.pop(serial, None)
            self._uplink.pop(serial, None)
        return removed

    def _firmware_events(
        self, snapshot: HubSnapshot, events: list[LinksysEvent]
    ) -> None:
        for node in snapshot.nodes:
            status = snapshot.firmware.get(node.device_id)
            version = status.available_version if status else None
            previous = self._firmware.get(node.serial)
            if (
                self._baseline
                and version is not None
                and version != previous
                and node.serial in self._firmware
            ):
                events.append(
                    LinksysEvent(
                        EventType.FIRMWARE_UPDATE_AVAILABLE,
                        node.name,
                        node.serial,
                        version,
                    )
                )
            self._firmware[node.serial] = version

    def _check_events(self, snapshot: HubSnapshot, events: list[LinksysEvent]) -> None:
        """Emit ``firmware_check_completed`` when the router finished a check.

        The router stamps every finished check, whether the owner asked for it,
        the router did it on its own schedule, or the Linksys app did. It checks
        the mesh as one, so the newest stamp of any node counts, once.
        """
        stamps = [
            status.last_check
            for status in snapshot.firmware.values()
            if status.last_check is not None
        ]
        if not stamps:
            return
        latest = max(stamps)
        previous = self._check_latest
        self._check_latest = latest
        if not self._baseline or (previous is not None and latest <= previous):
            return
        offered = next(
            (
                s.available_version
                for s in snapshot.firmware.values()
                if s.available_version
            ),
            None,
        )
        events.append(
            LinksysEvent(
                EventType.FIRMWARE_CHECK_COMPLETED,
                detail=offered,
                data={"update_available": offered is not None},
            )
        )

    def _setting_events(
        self, snapshot: HubSnapshot, events: list[LinksysEvent]
    ) -> None:
        """Emit an event when UPnP, DFS or guest Wi-Fi is switched on or off.

        The router states these explicitly, so they are not debounced. A change
        made in the Linksys app is reported as well as one made from here.
        """
        settings = snapshot.settings
        if settings is None:
            return
        for key, kind, value in (
            ("upnp", EventType.UPNP_CHANGED, settings.upnp_enabled),
            ("dfs", EventType.DFS_CHANGED, settings.dfs_enabled),
            ("guest", EventType.GUEST_WIFI_CHANGED, settings.guest_enabled),
        ):
            if value is None:
                continue
            if self._baseline and self._flags.get(key) not in (None, value):
                events.append(
                    LinksysEvent(kind, detail="enabled" if value else "disabled")
                )
            self._flags[key] = value

    def _installed_events(
        self, snapshot: HubSnapshot, events: list[LinksysEvent]
    ) -> None:
        """Emit the firmware install progress of each node.

        ``firmware_update_started`` fires when the router reports an install in
        progress. ``node_firmware_updated`` fires once the node runs a new
        version, is online again and reports no install in progress, so it
        means "done and ready".
        """
        for node in snapshot.nodes:
            status = snapshot.firmware.get(node.device_id)
            pending = bool(status and status.update_pending)
            was_pending = self._pending.get(node.serial)
            self._pending[node.serial] = pending
            version = node.firmware
            previous = self._installed.get(node.serial)
            ready = node.online and not pending
            if self._baseline and was_pending is False and pending:
                events.append(
                    LinksysEvent(
                        EventType.FIRMWARE_UPDATE_STARTED,
                        node.name,
                        node.serial,
                        status.available_version if status else None,
                    )
                )
            if not version:
                continue
            if previous is None:
                self._installed[node.serial] = version
            elif version != previous and ready:
                if self._baseline:
                    events.append(
                        LinksysEvent(
                            EventType.NODE_FIRMWARE_UPDATED,
                            node.name,
                            node.serial,
                            version,
                            data={"previous_version": previous},
                        )
                    )
                self._installed[node.serial] = version

    def _uplink_events(self, snapshot: HubSnapshot, events: list[LinksysEvent]) -> None:
        """Emit an event when a child node moves to another parent or link type."""
        names = {n.device_id: n.name for n in snapshot.nodes}
        for node in snapshot.nodes:
            # An offline node has no uplink to compare, so wait for it to return.
            if (
                node.role is not NodeRole.CHILD
                or node.backhaul is None
                or not node.online
                or node.parent_device_id is None
            ):
                continue
            kind = node.backhaul.connection_type
            tracker = self._uplink.setdefault(
                node.serial, _Debounced[tuple[str | None, str | None]](self._debounce)
            )
            if not tracker.observe((node.parent_device_id, kind)):
                continue
            data: dict[str, float | int | str] = {}
            if kind:
                data["connection_type"] = kind
            parent = names.get(node.parent_device_id or "")
            if parent:
                data["parent_name"] = parent
            events.append(
                LinksysEvent(
                    EventType.NODE_BACKHAUL_CHANGED,
                    node.name,
                    node.serial,
                    data=data,
                )
            )

    def _activity_events(
        self, snapshot: HubSnapshot, events: list[LinksysEvent]
    ) -> None:
        """Emit start/finish events for Channel Finder and the speed check.

        These are not debounced: the hub states them explicitly. A run that
        was already going when the integration started is not replayed.
        """
        scan = snapshot.channel_scan_running
        if scan is not None:
            if self._baseline and self._scan_running is not None:
                if scan and not self._scan_running:
                    events.append(LinksysEvent(EventType.CHANNEL_SCAN_STARTED))
                elif self._scan_running and not scan:
                    events.append(LinksysEvent(EventType.CHANNEL_SCAN_COMPLETED))
            self._scan_running = scan
        speed = snapshot.speed_test
        if speed is None:
            return
        known = self._baseline and self._speed_running is not None
        if known and speed.running and not self._speed_running:
            events.append(LinksysEvent(EventType.SPEED_TEST_STARTED))
        ended = known and bool(self._speed_running) and not speed.running
        self._speed_running = speed.running
        latest = speed.latest
        if latest is not None and latest.result_id is None:
            # Without an id a new result cannot be told from the previous one.
            self._speed_result_due = 0
            return
        if latest is not None and latest.result_id != self._speed_id:
            self._speed_result_due = 0
            self._speed_id = latest.result_id
            if known:
                events.append(_speed_finished(latest))
            return
        self._speed_without_result(ended, speed.running, events)

    def expect_channel_scan(self) -> None:
        """Follow a scan the router has just accepted, even if it is never seen."""
        if self._scan_running:
            return
        self._scan_requested_at = self._clock()
        self._channels_before = self._channels
        self._channels_after = None

    def _channel_events(
        self, snapshot: HubSnapshot, events: list[LinksysEvent]
    ) -> None:
        """Emit ``channels_selected`` once a scan is over and its channels are in use.

        The router applies the channels it finds by itself. They count as in use
        when every online node reports as many radios as before the scan, with
        the same channels on two refreshes in a row.
        """
        scanning = snapshot.channel_scan_running
        if scanning is None:
            return
        if scanning:
            self._scan_requested_at = None
            self._channels_after = None
            if self._channels_before is None:
                self._channels_before = self._channels
            return
        current = {n.serial: n.channels for n in snapshot.nodes if n.channels}
        before = self._channels_before
        if before is None:
            self._channels = current
            return
        if self._scan_requested_at is not None:
            if self._clock() - self._scan_requested_at < SCAN_UNSEEN_SECONDS:
                return
            self._scan_requested_at = None
        reported = all(
            len(n.channels) >= len(before.get(n.serial, ()))
            for n in snapshot.nodes
            if n.online
        )
        if not reported or current != self._channels_after:
            self._channels_after = current
            return
        self._channels = current
        self._channels_before = None
        self._channels_after = None
        events.append(_channels_selected(snapshot, before, current))

    def _speed_without_result(
        self, ended: bool, running: bool, events: list[LinksysEvent]
    ) -> None:
        """Report a speed check that ended but never got a result.

        The result may show up a little after the end, so it gets as many
        refreshes as any other change before the check counts as failed.
        """
        if running:
            self._speed_result_due = 0
        elif ended:
            self._speed_result_due = self._debounce
        elif self._speed_result_due:
            self._speed_result_due -= 1
            if not self._speed_result_due:
                events.append(LinksysEvent(EventType.SPEED_TEST_FAILED))

    def _client_events(self, snapshot: HubSnapshot, events: list[LinksysEvent]) -> None:
        """Emit joined/left per node; a roam is a leave on one and a join on another.

        Only the router reports clients, so bridge mode pauses tracking and
        forgets the state instead of reporting a mass leave. An unknown mode is
        one failed read: it pauses tracking but keeps the state, or whoever
        joined or left meanwhile would never be reported.
        """
        if snapshot.mode is NetworkMode.UNKNOWN:
            return
        if snapshot.mode is not NetworkMode.ROUTER:
            self._attached.clear()
            self._clients_seen = False
            return
        self._labels.update({n.device_id: (n.name, n.serial) for n in snapshot.nodes})
        now = {c.mac: c for c in snapshot.clients if c.connected and c.node_device_id}
        for mac, client in now.items():
            tracker = self._attached.get(mac)
            if tracker is None:
                tracker = self._attached[mac] = _Debounced[str | None](self._debounce)
                if self._clients_seen:
                    tracker.observe(None)  # first seen after startup: it just joined
            self._transition(tracker, client.node_device_id, mac, client.name, events)
        for mac in sorted(set(self._attached) - set(now)):
            tracker = self._attached[mac]
            known = snapshot.client_by_mac.get(mac)
            name = known.name if known is not None else mac
            self._transition(tracker, None, mac, name, events)
            if tracker.idle_absent:
                del self._attached[mac]
        self._clients_seen = True

    def _transition(
        self,
        tracker: _Debounced[str | None],
        node_device_id: str | None,
        mac: str,
        name: str,
        events: list[LinksysEvent],
    ) -> None:
        previous = tracker.confirmed
        if not tracker.observe(node_device_id):
            return
        for kind, device_id in (
            (EventType.CLIENT_LEFT, previous),
            (EventType.CLIENT_JOINED, node_device_id),
        ):
            label = self._labels.get(device_id) if device_id else None
            if label is not None:
                events.append(
                    LinksysEvent(
                        kind,
                        label[0],
                        label[1],
                        client_name=name,
                        client_mac=mac,
                    )
                )


def _channel_text(snapshot: HubSnapshot, channels: _Channels) -> str:
    """Return the channels per node, for example ``Office 11, 44; Den 6, 36``."""
    return "; ".join(
        f"{n.name} {', '.join(str(radio.channel) for radio in channels[n.serial])}"
        for n in snapshot.nodes
        if n.serial in channels
    )


def _channels_selected(
    snapshot: HubSnapshot, before: _Channels, current: _Channels
) -> LinksysEvent:
    data: dict[str, float | int | str] = {}
    if before:
        # Only nodes read both times: one that left or joined is no change.
        data["changed"] = any(
            before[serial] != current[serial] for serial in before.keys() & current
        )
        data["previous_channels"] = _channel_text(snapshot, before)
    return LinksysEvent(
        EventType.CHANNELS_SELECTED,
        detail=_channel_text(snapshot, current) or None,
        data=data,
    )


def _speed_finished(result: SpeedTestResult) -> LinksysEvent:
    if not result.success:
        return LinksysEvent(EventType.SPEED_TEST_FAILED, detail=result.exit_code)
    data: dict[str, float | int | str] = {}
    if result.download_mbps is not None:
        data["download_mbps"] = result.download_mbps
    if result.upload_mbps is not None:
        data["upload_mbps"] = result.upload_mbps
    if result.latency_ms is not None:
        data["latency_ms"] = result.latency_ms
    return LinksysEvent(EventType.SPEED_TEST_COMPLETED, data=data)

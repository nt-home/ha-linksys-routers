"""Tests for the debounced event detector."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import MappingProxyType

from custom_components.ha_linksys_routers.application.events import (
    ABSENT_LIMIT,
    CLIENT_EVENT_TYPES,
    EVENT_TYPES,
    HUB_EVENT_TYPES,
    SCAN_UNSEEN_SECONDS,
    EventDetector,
    EventType,
    LinksysEvent,
    _Debounced,
    stable_online_since,
)
from custom_components.ha_linksys_routers.domain.models import (
    Backhaul,
    Client,
    FirmwareStatus,
    HubIdentity,
    HubSnapshot,
    NetworkMode,
    Node,
    NodeRole,
    RadioChannel,
    SpeedTestResult,
    SpeedTestState,
    SystemStats,
    WanStatus,
)


def node(serial: str, *, online: bool = True, name: str | None = None) -> Node:
    """Build a child node."""
    return Node(
        device_id=f"id-{serial}",
        serial=serial,
        name=name or serial,
        model="MX2000",
        role=NodeRole.CHILD,
        online=online,
    )


def snap(
    nodes: tuple[Node, ...] = (),
    *,
    connected: bool | None = True,
    mode: NetworkMode = NetworkMode.ROUTER,
    firmware: dict[str, str] | None = None,
    clients: tuple[Client, ...] = (),
) -> HubSnapshot:
    """Build a snapshot; firmware maps device id to available version."""
    return HubSnapshot(
        identity=HubIdentity("S", "M", "1"),
        wan=WanStatus(connected, None, None, None, mode),
        nodes=nodes,
        clients=clients,
        firmware=MappingProxyType(
            {k: FirmwareStatus(v) for k, v in (firmware or {}).items()}
        ),
        stats=SystemStats(),
    )


def feed(det: EventDetector, *snaps: HubSnapshot) -> list[LinksysEvent]:
    """Feed snapshots and collect all events."""
    out: list[LinksysEvent] = []
    for s in snaps:
        events, _ = det.update(s)
        out += events
    return out


def types(events: list[LinksysEvent]) -> list[EventType]:
    """Event types only."""
    return [e.type for e in events]


def test_event_types_exported() -> None:
    """EVENT_TYPES lists all values."""
    assert "wan_connected" in EVENT_TYPES
    assert len(EVENT_TYPES) == len(EventType)


def test_debounced_helper() -> None:
    """The first value is baseline; changes need N consecutive sightings."""
    d = _Debounced[int](2)
    assert d.observe(1) is False and d.confirmed == 1
    assert d.observe(2) is False
    assert d.observe(1) is False  # flap resets
    assert d.observe(2) is False
    assert d.observe(3) is False  # different pending restarts
    assert d.observe(3) is True and d.confirmed == 3
    assert d.observe(3) is False


def test_no_replay_at_baseline() -> None:
    """The first snapshot yields no events at all."""
    det = EventDetector()
    events, removed = det.update(
        snap((node("A"), node("B", online=False)), firmware={"id-A": "2.0"})
    )
    assert events == [] and removed == []


def test_wan_disconnect_debounced() -> None:
    """WAN changes only fire after two consecutive refreshes."""
    det = EventDetector()
    assert feed(det, snap(connected=True)) == []
    assert feed(det, snap(connected=False)) == []
    events = feed(det, snap(connected=False))
    assert types(events) == [EventType.WAN_DISCONNECTED]
    assert feed(det, snap(connected=False)) == []
    assert feed(det, snap(connected=True)) == []
    assert types(feed(det, snap(connected=True))) == [EventType.WAN_CONNECTED]


def test_wan_flap_suppressed() -> None:
    """A one-refresh blip never fires."""
    det = EventDetector()
    out = feed(
        det,
        snap(connected=True),
        snap(connected=False),
        snap(connected=True),
        snap(connected=False),
        snap(connected=True),
    )
    assert out == []


def test_wan_unknown_ignored() -> None:
    """connected=None is ignored and does not reset debouncing."""
    det = EventDetector()
    feed(det, snap(connected=True))
    assert feed(det, snap(connected=False), snap(connected=None)) == []
    assert types(feed(det, snap(connected=False))) == [EventType.WAN_DISCONNECTED]


def test_mode_changed() -> None:
    """Mode changes are debounced and carry the new mode."""
    det = EventDetector()
    feed(det, snap(mode=NetworkMode.ROUTER))
    assert feed(det, snap(mode=NetworkMode.BRIDGE)) == []
    events = feed(det, snap(mode=NetworkMode.BRIDGE))
    assert events == [LinksysEvent(EventType.MODE_CHANGED, detail="bridge")]


def test_mode_unknown_ignored() -> None:
    """UNKNOWN mode never fires or changes baseline."""
    det = EventDetector()
    feed(det, snap(mode=NetworkMode.ROUTER))
    assert feed(det, *[snap(mode=NetworkMode.UNKNOWN)] * 5) == []
    assert feed(det, snap(mode=NetworkMode.ROUTER)) == []


def test_node_offline_online() -> None:
    """Node online state changes are debounced and carry name and serial."""
    det = EventDetector()
    feed(det, snap((node("A", name="Bedroom"),)))
    assert feed(det, snap((node("A", online=False, name="Bedroom"),))) == []
    events = feed(det, snap((node("A", online=False, name="Bedroom"),)))
    assert events == [LinksysEvent(EventType.NODE_OFFLINE, "Bedroom", "A")]
    feed(det, snap((node("A"),)))
    assert types(feed(det, snap((node("A"),)))) == [EventType.NODE_ONLINE]


def test_node_added_after_baseline_only() -> None:
    """New nodes after baseline fire node_added once; initial ones do not."""
    det = EventDetector()
    assert feed(det, snap((node("A"),))) == []
    events = feed(det, snap((node("A"), node("B", name="New"))))
    assert events == [LinksysEvent(EventType.NODE_ADDED, "New", "B")]
    assert feed(det, snap((node("A"), node("B")))) == []


def test_node_removed_after_three_absences() -> None:
    """A node is removed after ABSENT_LIMIT consecutive absent refreshes."""
    det = EventDetector()
    feed(det, snap((node("A"), node("B"))))
    for _ in range(ABSENT_LIMIT - 1):
        _, removed = det.update(snap((node("A"),)))
        assert removed == []
    events, removed = det.update(snap((node("A"),)))
    assert removed == ["B"]
    assert events == [LinksysEvent(EventType.NODE_REMOVED, "B", "B")]
    events, removed = det.update(snap((node("A"),)))
    assert events == [] and removed == []


def test_absent_counter_resets_on_return() -> None:
    """A node reappearing resets its absence count."""
    det = EventDetector()
    feed(det, snap((node("A"), node("B"))))
    feed(det, snap((node("A"),)), snap((node("A"),)))
    feed(det, snap((node("A"), node("B"))))
    _, removed = det.update(snap((node("A"),)))
    assert removed == []
    _, removed = det.update(snap((node("A"),)))
    assert removed == []
    _, removed = det.update(snap((node("A"),)))
    assert removed == ["B"]


def test_removed_node_readded_fires_node_added() -> None:
    """After removal a returning node is announced as added again."""
    det = EventDetector()
    feed(det, snap((node("A"), node("B"))))
    feed(det, *[snap((node("A"),))] * ABSENT_LIMIT)
    events = feed(det, snap((node("A"), node("B", name="Back"))))
    assert events == [LinksysEvent(EventType.NODE_ADDED, "Back", "B")]


def test_multiple_removed_sorted() -> None:
    """Several removals are returned sorted by serial."""
    det = EventDetector()
    feed(det, snap((node("C"), node("B"), node("A"))))
    removed: list[str] = []
    for _ in range(ABSENT_LIMIT):
        _, removed = det.update(snap(()))
    assert removed == ["A", "B", "C"]


def test_firmware_update_available() -> None:
    """A new available version fires once for a known node after baseline."""
    det = EventDetector()
    n = node("A", name="Hall")
    feed(det, snap((n,)))
    events = feed(det, snap((n,), firmware={"id-A": "2.0"}))
    assert events == [
        LinksysEvent(EventType.FIRMWARE_UPDATE_AVAILABLE, "Hall", "A", "2.0")
    ]
    assert feed(det, snap((n,), firmware={"id-A": "2.0"})) == []
    events = feed(det, snap((n,), firmware={"id-A": "2.1"}))
    assert [e.detail for e in events] == ["2.1"]
    # update installed then clears; no event, and the same version again re-fires
    assert feed(det, snap((n,))) == []
    assert [e.detail for e in feed(det, snap((n,), firmware={"id-A": "2.1"}))] == [
        "2.1"
    ]


def test_firmware_available_at_baseline_not_replayed() -> None:
    """A version already available at baseline does not fire."""
    det = EventDetector()
    n = node("A")
    assert (
        feed(
            det,
            snap((n,), firmware={"id-A": "2.0"}),
            snap((n,), firmware={"id-A": "2.0"}),
        )
        == []
    )


def test_firmware_for_node_added_later_not_announced_first_time() -> None:
    """A node first seen after baseline records firmware silently."""
    det = EventDetector()
    feed(det, snap((node("A"),)))
    events = feed(det, snap((node("A"), node("B")), firmware={"id-B": "9.9"}))
    assert types(events) == [EventType.NODE_ADDED]


def test_firmware_state_cleared_on_removal() -> None:
    """Removed nodes forget firmware state."""
    det = EventDetector()
    feed(det, snap((node("A"), node("B")), firmware={"id-B": "1.0"}))
    feed(det, *[snap((node("A"),))] * ABSENT_LIMIT)
    assert "B" not in det._firmware
    assert "B" not in det._online


def test_custom_debounce() -> None:
    """A debounce of 1 fires on the first change."""
    det = EventDetector(debounce=1)
    feed(det, snap(connected=True))
    assert types(feed(det, snap(connected=False))) == [EventType.WAN_DISCONNECTED]


def client(mac: str, on: str | None, name: str | None = None) -> Client:
    """Build a client attached to node serial ``on`` (None means offline)."""
    return Client(
        mac=mac,
        name=name or mac,
        connected=on is not None,
        node_device_id=f"id-{on}" if on else None,
    )


def client_snap(
    *clients: Client, mode: NetworkMode = NetworkMode.ROUTER
) -> HubSnapshot:
    """Snapshot with nodes A and B and the given clients."""
    return snap((node("A"), node("B")), clients=clients, mode=mode)


def tracking() -> EventDetector:
    """Detector with client events switched on."""
    return EventDetector(track_clients=True)


def test_client_event_types_split() -> None:
    """Client events are kept out of the hub event list."""
    assert "client_joined" in EVENT_TYPES and "client_left" in EVENT_TYPES
    assert "client_joined" not in HUB_EVENT_TYPES
    assert CLIENT_EVENT_TYPES == ["client_joined", "client_left"]


def test_clients_off_by_default() -> None:
    """Without the option no client event is ever produced."""
    det = EventDetector()
    assert not feed(det, client_snap(), client_snap(client("m1", "A")))
    assert not det._attached  # noqa: SLF001


def test_clients_no_replay_at_baseline() -> None:
    """Clients already connected at startup raise nothing."""
    det = tracking()
    assert (
        feed(det, client_snap(client("m1", "A")), client_snap(client("m1", "A"))) == []
    )


def test_client_joined_after_baseline_is_debounced() -> None:
    """A new client joins after two consecutive sightings, carrying its node."""
    det = tracking()
    first = feed(det, client_snap(), client_snap(client("m1", "A", "Phone")))
    assert first == []
    events = feed(det, client_snap(client("m1", "A", "Phone")))
    assert events == [
        LinksysEvent(
            EventType.CLIENT_JOINED, "A", "A", client_name="Phone", client_mac="m1"
        )
    ]
    assert feed(det, client_snap(client("m1", "A", "Phone"))) == []


def test_client_join_flap_suppressed() -> None:
    """A client seen once and gone again raises nothing."""
    det = tracking()
    assert not feed(
        det,
        client_snap(),
        client_snap(client("m1", "A")),
        client_snap(),
        client_snap(client("m1", "A")),
        client_snap(),
    )


def test_client_left_when_offline_or_removed() -> None:
    """A client that goes offline, or vanishes, leaves the node it was on."""
    det = tracking()
    feed(det, client_snap(client("m1", "A"), client("m2", "B")))
    events = feed(
        det,
        client_snap(client("m1", None), client("m2", "B")),
        client_snap(client("m1", None), client("m2", "B")),
    )
    assert [(e.type, e.node_serial, e.client_mac) for e in events] == [
        (EventType.CLIENT_LEFT, "A", "m1")
    ]
    gone = feed(det, client_snap(), client_snap())
    assert [(e.type, e.node_serial, e.client_mac) for e in gone] == [
        (EventType.CLIENT_LEFT, "B", "m2")
    ]
    assert not det._attached  # noqa: SLF001


def test_client_roam_leaves_one_node_and_joins_another() -> None:
    """Moving between nodes is one leave and one join."""
    det = tracking()
    feed(det, client_snap(client("m1", "A")))
    events = feed(det, client_snap(client("m1", "B")), client_snap(client("m1", "B")))
    assert [(e.type, e.node_serial) for e in events] == [
        (EventType.CLIENT_LEFT, "A"),
        (EventType.CLIENT_JOINED, "B"),
    ]


def test_client_events_paused_outside_router_mode() -> None:
    """Bridge mode reports no clients; that must not look like everyone leaving."""
    det = tracking()
    feed(det, client_snap(client("m1", "A")))
    bridge = client_snap(mode=NetworkMode.BRIDGE)
    # Only the mode change is announced, never a mass client leave.
    assert types(feed(det, bridge, bridge, bridge)) == [EventType.MODE_CHANGED]
    # Back in router mode the client state is re-learned silently.
    back = client_snap(client("m1", "A"))
    assert EventType.CLIENT_JOINED not in types(feed(det, back, back, back))


def test_client_on_unlisted_node_is_ignored() -> None:
    """A client on a node that is not in the snapshot has no node to report."""
    det = tracking()
    feed(det, client_snap(client("m1", "A")))
    moved = client_snap(client("m1", "Z"))
    events = feed(det, moved, moved)
    assert [(e.type, e.node_serial) for e in events] == [(EventType.CLIENT_LEFT, "A")]


# channel scan and speed check -------------------------------------------------


def act(
    *,
    scan: bool | None = False,
    speed: SpeedTestState | None = None,
) -> HubSnapshot:
    """Build a snapshot carrying activity state."""
    base = snap()
    return HubSnapshot(
        identity=base.identity,
        wan=base.wan,
        nodes=base.nodes,
        clients=base.clients,
        firmware=base.firmware,
        stats=base.stats,
        channel_scan_running=scan,
        speed_test=speed,
    )


def result(result_id: int, code: str = "Success") -> SpeedTestResult:
    """Build a finished speed result."""
    return SpeedTestResult(result_id, None, code, 92.0, 95.0, 3.0)


def test_channel_scan_events() -> None:
    """Start and finish fire once each and never replay at baseline."""
    det = EventDetector()
    assert feed(det, act(scan=True)) == []
    assert types(feed(det, act(scan=True))) == []
    assert types(feed(det, act(scan=False))) == [EventType.CHANNEL_SCAN_COMPLETED]
    assert types(feed(det, act(scan=False))) == [EventType.CHANNELS_SELECTED]
    assert feed(det, act(scan=False)) == []
    assert types(feed(det, act(scan=True))) == [EventType.CHANNEL_SCAN_STARTED]


def test_channel_scan_unsupported_is_silent() -> None:
    """None means unsupported: no events and no state kept."""
    det = EventDetector()
    assert feed(det, act(scan=None), act(scan=None)) == []
    assert feed(det, act(scan=False)) == []
    assert types(feed(det, act(scan=True))) == [EventType.CHANNEL_SCAN_STARTED]


def tuned(
    channels: dict[str, tuple[int, ...]],
    *,
    scan: bool | None = False,
    offline: tuple[str, ...] = (),
) -> HubSnapshot:
    """Build a snapshot of nodes on the given 5 GHz channels."""
    nodes = tuple(
        replace(
            node(serial, online=serial not in offline),
            channels=tuple(
                RadioChannel("5GHz", number, index)
                for index, number in enumerate(numbers, start=1)
            ),
        )
        for serial, numbers in channels.items()
    )
    return replace(act(scan=scan), nodes=nodes)


OLD = {"A": (36,), "B": (44,)}
NEW = {"A": (149,), "B": (44,)}


def selected(events: list[LinksysEvent]) -> list[LinksysEvent]:
    """Return only the channel selection events."""
    return [e for e in events if e.type is EventType.CHANNELS_SELECTED]


def test_channels_selected_after_two_equal_reads() -> None:
    """The event waits for stable channels and carries old and new numbers."""
    det = EventDetector()
    feed(det, tuned(OLD), tuned(OLD, scan=True))
    assert selected(feed(det, tuned(OLD), tuned(NEW))) == []
    (event,) = selected(feed(det, tuned(NEW), tuned(NEW)))
    assert event.detail == "A 149; B 44"
    assert event.data == {"changed": True, "previous_channels": "A 36; B 44"}


def test_channels_selected_without_a_change() -> None:
    """Staying on the best channels is a finished selection too."""
    det = EventDetector()
    feed(det, tuned(OLD), tuned(OLD, scan=True))
    (event,) = selected(feed(det, tuned(OLD), tuned(OLD)))
    assert event.data is not None
    assert event.data["changed"] is False


def test_channels_selected_waits_for_every_online_radio() -> None:
    """A radio that is not back yet holds the event; an offline node does not."""
    det = EventDetector()
    both = {"A": (36, 149), "B": (44,)}
    feed(det, tuned(both), tuned(both, scan=True))
    partial = tuned({"A": (36,), "B": (44,)})
    assert selected(feed(det, partial, partial, partial)) == []
    gone = tuned({"A": (40, 153), "B": ()}, offline=("B",))
    (event,) = selected(feed(det, gone, gone))
    assert event.detail == "A 40, 153"


def test_refused_read_does_not_end_a_selection() -> None:
    """A read without a scan state says nothing about the channels."""
    det = EventDetector()
    feed(det, tuned(OLD), tuned(OLD, scan=True))
    assert selected(feed(det, tuned(NEW), tuned({"A": ()}, scan=None))) == []
    assert len(selected(feed(det, tuned(NEW)))) == 1


def test_selection_without_channel_list_still_ends() -> None:
    """Firmware that reports only the scan state gives an event without numbers."""
    det = EventDetector()
    feed(det, act(), act(scan=True))
    (event,) = selected(feed(det, act(), act()))
    assert (event.detail, event.data) == (None, {})


def test_channel_change_without_a_scan_is_not_a_selection() -> None:
    """The router moving a channel by itself (radar) is not a finished scan."""
    det = EventDetector()
    assert feed(det, tuned(OLD), tuned(NEW), tuned(NEW)) == []


def test_requested_scan_that_is_never_seen_running_ends() -> None:
    """A scan hidden by a silent router is over after the grace period."""
    now = 0.0
    det = EventDetector(clock=lambda: now)
    feed(det, tuned(OLD))
    det.expect_channel_scan()
    assert feed(det, tuned(NEW), tuned(NEW)) == []
    now = SCAN_UNSEEN_SECONDS
    (event,) = feed(det, tuned(NEW), tuned(NEW))
    assert event.type is EventType.CHANNELS_SELECTED
    assert event.data == {"changed": True, "previous_channels": "A 36; B 44"}


def test_requested_scan_already_seen_needs_no_grace() -> None:
    """The grace period only covers a scan that was not seen running."""
    det = EventDetector(clock=lambda: 0.0)
    feed(det, tuned(OLD), tuned(OLD, scan=True))
    det.expect_channel_scan()
    assert len(selected(feed(det, tuned(NEW), tuned(NEW)))) == 1


def test_speed_test_events() -> None:
    """A run fires started, then completed with the numbers."""
    det = EventDetector()
    idle = SpeedTestState(False, result(1))
    assert feed(det, act(speed=idle)) == []
    started = feed(det, act(speed=SpeedTestState(True, result(1))))
    assert types(started) == [EventType.SPEED_TEST_STARTED]
    assert feed(det, act(speed=SpeedTestState(True, result(1)))) == []
    done = feed(det, act(speed=SpeedTestState(False, result(2))))
    assert types(done) == [EventType.SPEED_TEST_COMPLETED]
    assert done[0].data == {
        "download_mbps": 92.0,
        "upload_mbps": 95.0,
        "latency_ms": 3.0,
    }
    assert feed(det, act(speed=SpeedTestState(False, result(2)))) == []


def test_speed_test_failed_event() -> None:
    """A finished run without a success exit code is a failure event."""
    det = EventDetector()
    feed(det, act(speed=SpeedTestState(False, None)))
    out = feed(det, act(speed=SpeedTestState(False, result(1, "AbortedByUser"))))
    assert types(out) == [EventType.SPEED_TEST_FAILED]
    assert out[0].detail == "AbortedByUser"
    assert out[0].data is None


def test_speed_test_completed_without_numbers() -> None:
    """Missing numbers are left out of the event data."""
    det = EventDetector()
    feed(det, act(speed=SpeedTestState(False, None)))
    bare = SpeedTestResult(5, None, "Success")
    out = feed(det, act(speed=SpeedTestState(False, bare)))
    assert types(out) == [EventType.SPEED_TEST_COMPLETED]
    assert out[0].data == {}


def test_speed_test_existing_result_not_replayed_and_idless_ignored() -> None:
    """The first result is baseline; results without an id never fire."""
    det = EventDetector()
    assert feed(det, act(speed=SpeedTestState(False, result(4)))) == []
    idless = SpeedTestResult(None, None, "Success")
    assert feed(det, act(speed=SpeedTestState(False, idless))) == []
    fresh = EventDetector()
    feed(fresh, act(speed=SpeedTestState(True, idless)))
    assert feed(fresh, *[act(speed=SpeedTestState(False, idless))] * 4) == []
    assert feed(det, act(speed=SpeedTestState(False, result(4)))) == []


def test_speed_test_that_ends_without_a_result_fails() -> None:
    """A run that leaves no result is a failure, after time for a late one."""
    running = act(speed=SpeedTestState(True, result(1)))
    ended = act(speed=SpeedTestState(False, result(1)))
    det = EventDetector()
    feed(det, ended, running)
    assert feed(det, ended, ended) == []
    out = feed(det, ended)
    assert out == [LinksysEvent(EventType.SPEED_TEST_FAILED)]
    assert feed(det, ended, ended) == []
    # A result that is one refresh late still counts as a completed check.
    feed(det, running, ended)
    late = act(speed=SpeedTestState(False, result(2)))
    assert types(feed(det, late, late, late)) == [EventType.SPEED_TEST_COMPLETED]
    # A new run started before the verdict replaces the old one.
    feed(det, running, late, running)
    assert feed(det, running, running) == []


def test_speed_test_unsupported_is_silent() -> None:
    """No speed state means nothing to report."""
    det = EventDetector()
    assert feed(det, act(speed=None), act(speed=None)) == []


def _snap_with(
    boot: datetime | None = None, ip: str | None = None, *, nodes: bool = True
) -> HubSnapshot:
    primary = replace(node("A"), role=NodeRole.PRIMARY)
    base = snap((primary,) if nodes else ())
    return replace(
        base,
        wan=WanStatus(True, None, None, ip, NetworkMode.ROUTER),
        stats=SystemStats(online_since=boot),
    )


def test_reboot_detected_when_boot_time_moves_later() -> None:
    """A later boot time means the primary restarted; jitter does not count."""
    t0 = datetime(2026, 11, 30, 8, 0, tzinfo=UTC)
    det = EventDetector()
    events = feed(
        det,
        _snap_with(t0),
        _snap_with(t0 + timedelta(seconds=30)),  # jitter
        _snap_with(t0 + timedelta(hours=2)),  # reboot
        _snap_with(t0 + timedelta(hours=2, seconds=5)),
    )
    assert types(events) == [EventType.NODE_REBOOTED]
    assert events[0].node_serial == "A"


def test_reboot_without_primary_and_unknown_boot() -> None:
    """No uptime means no event; a missing primary still reports the reboot."""
    t0 = datetime(2026, 11, 30, 8, 0, tzinfo=UTC)
    det = EventDetector()
    assert feed(det, _snap_with(None), _snap_with(t0)) == []
    events = feed(det, _snap_with(t0 + timedelta(hours=1), nodes=False))
    assert types(events) == [EventType.NODE_REBOOTED]
    assert events[0].node_name is None


def test_wan_ip_change_event() -> None:
    """A changed WAN address fires once; baseline and missing IP stay quiet."""
    det = EventDetector()
    assert feed(det, _snap_with(ip="1.1.1.1"), _snap_with(ip=None)) == []
    events = feed(det, _snap_with(ip="1.1.1.1"), _snap_with(ip="2.2.2.2"))
    assert types(events) == [EventType.WAN_IP_CHANGED]
    assert events[0].detail == "2.2.2.2"


def test_stable_online_since() -> None:
    """Jitter keeps the old boot time; a real change replaces it."""
    t0 = datetime(2026, 11, 30, 8, 0, tzinfo=UTC)
    assert stable_online_since(None, t0) == t0
    assert stable_online_since(t0, None) is None
    assert stable_online_since(t0, t0 + timedelta(seconds=3)) == t0
    later = t0 + timedelta(hours=1)
    assert stable_online_since(t0, later) == later


def child(
    serial: str,
    *,
    firmware: str | None = "1.0",
    parent: str | None = "id-P",
    kind: str | None = "Wired",
    online: bool = True,
) -> Node:
    """Build a child node with firmware and an uplink."""
    return replace(
        node(serial, online=online),
        firmware=firmware,
        parent_device_id=parent,
        backhaul=Backhaul(kind, None, None, None),
    )


def test_firmware_updated_event_reports_both_versions() -> None:
    """A new installed version fires once; the first reading never does."""
    det = EventDetector()
    events = feed(
        det,
        snap((child("A"),)),
        snap((child("A", firmware=None),)),
        snap((child("A", firmware="1.1"),)),
        snap((child("A", firmware="1.1"),)),
    )
    assert [e.type for e in events] == [EventType.NODE_FIRMWARE_UPDATED]
    assert events[0].detail == "1.1"
    assert events[0].data == {"previous_version": "1.0"}


def test_backhaul_change_is_debounced_and_ignores_offline() -> None:
    """A parent or link change fires after two reads; offline nodes are skipped."""
    det = EventDetector()
    assert feed(det, snap((child("A"),))) == []
    assert feed(det, snap((child("A", kind="Wireless"),))) == []
    events = feed(det, snap((child("A", kind="Wireless"),)))
    assert [e.type for e in events] == [EventType.NODE_BACKHAUL_CHANGED]
    assert events[0].data == {"connection_type": "Wireless"}
    gone = child("A", parent=None, kind="Wired", online=False)
    types = {e.type for e in feed(det, *[snap((gone,))] * 3)}
    assert EventType.NODE_BACKHAUL_CHANGED not in types
    back = child("A", kind="Wireless")
    types = {e.type for e in feed(det, snap((back,)), snap((back,)))}
    assert EventType.NODE_BACKHAUL_CHANGED not in types


def test_backhaul_change_names_the_new_parent() -> None:
    """The event carries the parent's name when the parent is a known node."""
    det = EventDetector()
    parent = replace(node("P", name="Hall"), role=NodeRole.PRIMARY)
    parent = replace(parent, device_id="id-Q")
    feed(det, snap((parent, child("A"))))
    moved = child("A", parent="id-Q")
    events = feed(det, snap((parent, moved)), snap((parent, moved)))
    assert events[0].data == {"connection_type": "Wired", "parent_name": "Hall"}


def test_node_scoped_types_are_hub_event_types() -> None:
    """New types are announced by the hub event entity."""
    for kind in (
        EventType.NODE_REBOOT_REQUESTED,
        EventType.NODE_BACKHAUL_CHANGED,
        EventType.NODE_FIRMWARE_UPDATED,
    ):
        assert kind.value in HUB_EVENT_TYPES


def test_absent_node_counts_as_offline_and_back_online() -> None:
    """A rebooting node leaves the device list: that is offline, then online."""
    det = EventDetector()
    feed(det, snap((node("A"), node("B", name="Den"))))
    assert feed(det, snap((node("A"),))) == []
    assert feed(det, snap((node("A"),))) == [
        LinksysEvent(EventType.NODE_OFFLINE, "Den", "B")
    ]
    assert feed(det, snap((node("A"), node("B", name="Den")))) == []
    assert feed(det, snap((node("A"), node("B", name="Den")))) == [
        LinksysEvent(EventType.NODE_ONLINE, "Den", "B")
    ]


def test_absent_node_is_kept_until_the_time_limit() -> None:
    """Fast polling must not remove a rebooting node (and its Activity)."""
    now = [0.0]
    det = EventDetector(absent_seconds=900, clock=lambda: now[0])
    feed(det, snap((node("A"), node("B"))))
    for _ in range(ABSENT_LIMIT * 10):
        now[0] += 5
        _, removed = det.update(snap((node("A"),)))
        assert removed == []
    now[0] += 900
    events, removed = det.update(snap((node("A"),)))
    assert removed == ["B"]
    assert LinksysEvent(EventType.NODE_REMOVED, "B", "B") in events


def _checked(stamp: datetime | None, version: str | None = None) -> HubSnapshot:
    primary = replace(node("A"), role=NodeRole.PRIMARY)
    child = node("B")
    status = {
        n.device_id: FirmwareStatus(version, last_check=stamp) for n in (primary, child)
    }
    return replace(snap((primary, child)), firmware=MappingProxyType(status))


def _only_checks(events: list[LinksysEvent]) -> list[LinksysEvent]:
    return [e for e in events if e.type is EventType.FIRMWARE_CHECK_COMPLETED]


def test_firmware_check_completed_reported_once_for_the_router() -> None:
    """A new check time fires one event, not one per node and not at start."""
    det = EventDetector()
    t0 = datetime(2026, 12, 1, tzinfo=UTC)
    assert feed(det, _checked(t0)) == []
    assert feed(det, _checked(t0)) == []
    events = _only_checks(feed(det, _checked(t0 + timedelta(minutes=5), "2.0")))
    assert [(e.type, e.detail) for e in events] == [
        (EventType.FIRMWARE_CHECK_COMPLETED, "2.0")
    ]
    assert events[0].data == {"update_available": True}
    events = _only_checks(feed(det, _checked(t0 + timedelta(minutes=9))))
    assert events[0].data == {"update_available": False}
    assert feed(det, _checked(None)) == []


def _with_settings(**flags: bool | None) -> HubSnapshot:
    from custom_components.ha_linksys_routers.domain.models import HubSettings

    return replace(snap(), settings=HubSettings(**flags))


def test_setting_changes_are_reported_once() -> None:
    """UPnP, DFS and guest Wi-Fi changes fire an event; the start does not."""
    det = EventDetector()
    assert feed(det, _with_settings(upnp_enabled=True, dfs_enabled=False)) == []
    events = feed(
        det,
        _with_settings(upnp_enabled=False, dfs_enabled=False, guest_enabled=True),
        _with_settings(upnp_enabled=False, dfs_enabled=True, guest_enabled=False),
    )
    assert [(e.type, e.detail) for e in events] == [
        (EventType.UPNP_CHANGED, "disabled"),
        (EventType.DFS_CHANGED, "enabled"),
        (EventType.GUEST_WIFI_CHANGED, "disabled"),
    ]
    assert feed(det, snap()) == []


def test_new_event_types_are_hub_events() -> None:
    """The new events reach the hub event entity and automations."""
    for kind in (
        EventType.FIRMWARE_CHECK_REQUESTED,
        EventType.FIRMWARE_CHECK_COMPLETED,
        EventType.UPNP_CHANGED,
        EventType.DFS_CHANGED,
        EventType.GUEST_WIFI_CHANGED,
        EventType.SETTING_CHANGE_REQUESTED,
    ):
        assert kind.value in HUB_EVENT_TYPES

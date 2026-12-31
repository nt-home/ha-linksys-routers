"""Tests for the allow-list JNAP mapper."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from custom_components.ha_linksys_routers.domain.models import (
    NetworkMode,
    Node,
    NodeRole,
    RadioChannel,
)
from custom_components.ha_linksys_routers.infrastructure import mapper
from tests.emulator.server import client_device, node_device, three_node_mesh

HOSTILE: list[Any] = [None, 1, 1.5, True, "", "  ", [], {}, ["x"], {"a": 1}]


# identity -------------------------------------------------------------------


def test_identity_full() -> None:
    """A complete payload maps all fields."""
    ident = mapper.map_identity(
        {
            "serialNumber": " SER1 ",
            "modelNumber": "MX2000",
            "firmwareVersion": "1.2",
            "hardwareVersion": "2",
            "manufacturer": "Acme",
            "services": ["a", "b", "", 5, None, "a"],
        }
    )
    assert ident is not None
    assert ident.serial == "SER1"
    assert ident.model == "MX2000"
    assert ident.firmware == "1.2"
    assert ident.hardware == "2"
    assert ident.manufacturer == "Acme"
    assert ident.services == frozenset({"a", "b"})


def test_identity_defaults() -> None:
    """Missing optional fields fall back to defaults."""
    ident = mapper.map_identity({"serialNumber": "S"})
    assert ident is not None
    assert (ident.model, ident.firmware, ident.hardware) == ("Linksys", "unknown", None)
    assert ident.manufacturer == "Linksys"
    assert ident.services == frozenset()


@pytest.mark.parametrize("bad", HOSTILE)
def test_identity_hostile_serial(bad: Any) -> None:
    """A non-string or blank serial yields None."""
    assert mapper.map_identity({"serialNumber": bad}) is None


@pytest.mark.parametrize("bad", HOSTILE)
def test_identity_hostile_others(bad: Any) -> None:
    """Hostile optional values never raise."""
    ident = mapper.map_identity(
        {
            "serialNumber": "S",
            "modelNumber": bad,
            "firmwareVersion": bad,
            "hardwareVersion": bad,
            "manufacturer": bad,
            "services": bad,
        }
    )
    assert ident is not None
    assert ident.model == "Linksys"
    assert ident.firmware == "unknown"


def test_identity_truncates_long_strings() -> None:
    """Strings are capped at the longest state Home Assistant accepts."""
    ident = mapper.map_identity({"serialNumber": "x" * 1000})
    assert ident is not None
    assert len(ident.serial) == 255


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ({"mode": "Master"}, True),
        ({"mode": "master"}, True),
        ({}, True),
        ({"mode": ""}, True),
        ({"mode": 5}, True),
        ({"mode": "Slave"}, False),
        ({"mode": "unconfigured"}, False),
    ],
)
def test_is_primary_mode(output: dict[str, Any], expected: bool) -> None:
    """Only an explicit non-master mode is not primary."""
    assert mapper.is_primary_mode(output) is expected


# wan ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("output", "mode", "wan_type"),
    [
        ({"detectedWANType": "DHCP"}, NetworkMode.ROUTER, "DHCP"),
        ({"detectedWANType": "Bridge"}, NetworkMode.BRIDGE, "Bridge"),
        ({"detectedWANType": "BRIDGED"}, NetworkMode.BRIDGE, "BRIDGED"),
        ({"wanConnection": {"wanType": "Static"}}, NetworkMode.ROUTER, "Static"),
        ({"wanConnection": {"wanType": "Bridge"}}, NetworkMode.BRIDGE, "Bridge"),
        (
            {"detectedWANType": "DHCP", "wanConnection": {"wanType": "Bridge"}},
            NetworkMode.ROUTER,
            "DHCP",
        ),
        ({}, NetworkMode.UNKNOWN, None),
        ({"detectedWANType": 5, "wanConnection": "x"}, NetworkMode.UNKNOWN, None),
    ],
)
def test_wan_mode_detection(
    output: dict[str, Any], mode: NetworkMode, wan_type: str | None
) -> None:
    """Bridge versus router is derived from detected type then connection type."""
    wan = mapper.map_wan(output)
    assert wan.mode is mode
    assert wan.wan_type == wan_type


def test_wan_status_and_ip() -> None:
    """Status is lower-cased and connected derived from it."""
    wan = mapper.map_wan(
        {
            "detectedWANType": "DHCP",
            "wanStatus": "Connected",
            "wanConnection": {"ipAddress": "203.0.113.9"},
        }
    )
    assert (wan.connected, wan.status, wan.ip_address) == (
        True,
        "connected",
        "203.0.113.9",
    )
    down = mapper.map_wan({"wanStatus": "Disconnected"})
    assert down.connected is False and down.status == "disconnected"
    none = mapper.map_wan({"wanStatus": 3})
    assert none.connected is None and none.status is None
    assert none.ip_address is None


# backhaul -------------------------------------------------------------------


def test_backhaul_mapping() -> None:
    """Backhaul entries map keyed by UUID with signal and speed."""
    result = mapper.map_backhaul(
        {
            "backhaulDevices": [
                {
                    "deviceUUID": "n2",
                    "connectionType": "Wireless",
                    "speedMbps": "866",
                    "parentIPAddress": "192.0.2.1",
                    "wirelessConnectionInfo": {"stationRSSI": -57.9},
                },
                {"deviceUUID": "n3", "connectionType": "Wired", "speedMbps": 0},
                {"deviceUUID": "n4"},
                {"connectionType": "Wired"},
                "junk",
            ]
        }
    )
    assert set(result) == {"n2", "n3", "n4"}
    assert result["n2"].connection_type == "wireless"
    assert result["n2"].speed_mbps == 866.0
    assert result["n2"].signal_dbm == -57
    assert result["n2"].parent_ip == "192.0.2.1"
    assert result["n3"].speed_mbps is None
    assert result["n3"].signal_dbm is None
    assert result["n4"].connection_type is None


@pytest.mark.parametrize("bad", HOSTILE)
def test_backhaul_hostile(bad: Any) -> None:
    """Hostile values never raise."""
    assert mapper.map_backhaul({"backhaulDevices": bad}) == {}
    result = mapper.map_backhaul(
        {
            "backhaulDevices": [
                {
                    "deviceUUID": "n",
                    "connectionType": bad,
                    "speedMbps": bad,
                    "parentIPAddress": bad,
                    "wirelessConnectionInfo": bad,
                }
            ]
        }
    )
    assert "n" in result
    assert result["n"].signal_dbm is None


# devices --------------------------------------------------------------------


def test_devices_nodes_vs_clients() -> None:
    """The nodeType field tells nodes from clients; clients are counted per node."""
    nodes, clients = mapper.map_devices(
        {"devices": three_node_mesh(with_clients=3)}, {}, include_clients=True
    )
    assert [n.serial for n in nodes] == [
        "12K10M12345678",
        "12K10M22222222",
        "12K10M33333333",
    ]
    assert nodes[0].role is NodeRole.PRIMARY
    assert nodes[1].role is NodeRole.CHILD
    # clients 1 and 3 -> node-2 ; client 2 -> node-1
    assert [n.client_count for n in nodes] == [1, 2, 0]
    assert len(clients) == 3
    assert clients[0].mac == "aa:bb:cc:00:00:01"
    assert clients[0].connected is True
    assert clients[0].node_device_id == "node-2"
    assert clients[0].connection_type == "Wireless"
    assert clients[0].ip_address == "192.0.2.11"


def test_devices_exclude_clients_still_counts() -> None:
    """include_clients False omits clients but keeps counts."""
    nodes, clients = mapper.map_devices(
        {"devices": three_node_mesh(with_clients=3)}, {}, include_clients=False
    )
    assert clients == ()
    assert sum(n.client_count or 0 for n in nodes) == 3


def test_disconnected_client() -> None:
    """A client without connections is offline and not counted."""
    nodes, clients = mapper.map_devices(
        {
            "devices": [
                node_device("n1", "SER1", "Master", "A"),
                client_device(1, "n1", connected=False),
            ]
        },
        {},
        include_clients=True,
    )
    assert nodes[0].client_count == 0
    assert clients[0].connected is False
    assert clients[0].node_device_id is None
    assert clients[0].ip_address is None


def test_node_fields_and_backhaul() -> None:
    """Node fields come from allow-listed keys and backhaul is attached."""
    backhaul = mapper.map_backhaul(
        {"backhaulDevices": [{"deviceUUID": "node-2", "connectionType": "Wired"}]}
    )
    nodes, _ = mapper.map_devices(
        {"devices": three_node_mesh(with_clients=0)}, backhaul, include_clients=True
    )
    child = nodes[1]
    assert child.name == "Bedroom"
    assert child.model == "MX2000"
    assert child.hardware == "1"
    assert child.firmware == "1.1.7.210469"
    assert child.mac == "00:11:22:33:44:22"
    assert child.ip_address == "192.0.2.2"
    assert child.parent_device_id == "node-1"
    assert child.online is True
    assert child.backhaul is not None
    assert child.backhaul.connection_type == "wired"
    assert nodes[0].backhaul is None


def test_node_offline_child_but_primary_always_online() -> None:
    """Children without connections are offline; the primary is always online."""
    nodes, _ = mapper.map_devices(
        {
            "devices": [
                node_device("n1", "SER1", "Master", "A", connected=False),
                node_device("n2", "SER2", "Slave", "B", connected=False),
            ]
        },
        {},
        include_clients=True,
    )
    assert nodes[0].online is True
    assert nodes[1].online is False
    assert nodes[1].ip_address is None
    assert nodes[1].parent_device_id is None


def test_node_type_case_and_unknown_type_is_child() -> None:
    """Matching nodeType is case-insensitive; other types are children."""
    nodes, _ = mapper.map_devices(
        {
            "devices": [
                node_device("n1", "SER1", "MASTER", "A"),
                node_device("n2", "SER2", "Repeater", "B"),
            ]
        },
        {},
        include_clients=True,
    )
    assert [n.role for n in nodes] == [NodeRole.PRIMARY, NodeRole.CHILD]


def test_node_requires_serial_and_device_id() -> None:
    """Nodes missing a serial or deviceID are dropped."""
    no_serial = node_device("n1", "SER1", "Master", "A")
    no_serial["unit"] = {}
    no_id = node_device("n2", "SER2", "Slave", "B")
    del no_id["deviceID"]
    bad_unit = node_device("n3", "SER3", "Slave", "C")
    bad_unit["unit"] = "x"
    nodes, clients = mapper.map_devices(
        {"devices": [no_serial, no_id, bad_unit]}, {}, include_clients=True
    )
    assert nodes == () and clients == ()


def test_node_name_fallbacks() -> None:
    """Name falls back from userDeviceName to friendlyName to model+serial."""
    user = node_device("n1", "SER11111", "Master", "Friendly")
    user["properties"] = [{"name": "userDeviceName", "value": "Custom"}]
    friendly = node_device("n2", "SER22222", "Slave", "Friendly")
    friendly["properties"] = [{"name": "userDeviceName", "value": ""}]
    model = node_device("n3", "SER33333", "Slave", "")
    model["properties"] = []
    bare = node_device("n4", "SER44444", "Slave", "")
    bare["properties"] = "x"
    bare["model"] = "x"
    nodes, _ = mapper.map_devices(
        {"devices": [user, friendly, model, bare]}, {}, include_clients=True
    )
    assert [n.name for n in nodes] == [
        "Custom",
        "Friendly",
        "MX2000 3333",
        "Linksys 4444",
    ]
    assert nodes[3].model == "Linksys"


def test_mac_sources() -> None:
    """MAC comes from knownInterfaces, else knownMACAddresses, else none."""
    a = node_device("n1", "SER1", "Master", "A")
    a["knownInterfaces"] = [{"macAddress": ""}, {"macAddress": "AA:AA:AA:AA:AA:AA"}]
    b = node_device("n2", "SER2", "Slave", "B")
    del b["knownInterfaces"]
    b["knownMACAddresses"] = ["BB:BB:BB:BB:BB:BB"]
    c = node_device("n3", "SER3", "Slave", "C")
    del c["knownInterfaces"]
    c["knownMACAddresses"] = [5]
    d = node_device("n4", "SER4", "Slave", "D")
    del d["knownInterfaces"]
    d["knownMACAddresses"] = []
    nodes, _ = mapper.map_devices({"devices": [a, b, c, d]}, {}, include_clients=True)
    assert [n.mac for n in nodes] == [
        "aa:aa:aa:aa:aa:aa",
        "bb:bb:bb:bb:bb:bb",
        None,
        None,
    ]


def test_clients_without_mac_skipped_and_naming() -> None:
    """Clients need a MAC; names fall back to friendlyName then MAC."""
    no_mac = client_device(1, "n1")
    no_mac["knownInterfaces"] = []
    named = client_device(2, "n1")
    named["properties"] = [{"name": "userDeviceName", "value": "Phone"}]
    friendly = client_device(3, "n1")
    anon = client_device(4, "n1")
    anon["friendlyName"] = None
    _, clients = mapper.map_devices(
        {"devices": [no_mac, named, friendly, anon]}, {}, include_clients=True
    )
    assert [c.name for c in clients] == ["Phone", "client-3", "aa:bb:cc:00:00:04"]


def test_client_connection_type_first_non_empty() -> None:
    """connection_type is the first usable interfaceType."""
    dev = client_device(1, "n1")
    dev["knownInterfaces"] = [
        {"macAddress": "AA:AA:AA:AA:AA:01", "interfaceType": ""},
        {"macAddress": "AA:AA:AA:AA:AA:02", "interfaceType": "Wired"},
    ]
    _, clients = mapper.map_devices({"devices": [dev]}, {}, include_clients=True)
    assert clients[0].connection_type == "Wired"
    dev["knownInterfaces"] = [{"macAddress": "AA:AA:AA:AA:AA:01"}]
    _, clients = mapper.map_devices({"devices": [dev]}, {}, include_clients=True)
    assert clients[0].connection_type is None


@pytest.mark.parametrize("bad", HOSTILE)
def test_devices_hostile_container(bad: Any) -> None:
    """A non-list devices value yields nothing."""
    assert mapper.map_devices({"devices": bad}, {}, include_clients=True) == ((), ())


def test_devices_hostile_entries_and_fields() -> None:
    """Non-dict entries and wrongly typed fields are ignored."""
    weird_node = {
        "deviceID": "n1",
        "nodeType": "Master",
        "unit": {"serialNumber": "SER1"},
        "connections": ["x", None, {"ipAddress": 5, "parentDeviceID": []}],
        "properties": [None, {"name": 1, "value": 2}],
        "knownInterfaces": "nope",
    }
    weird_client = {
        "knownMACAddresses": ["AA:AA:AA:AA:AA:AA"],
        "connections": [{"parentDeviceID": "n1"}, {"parentDeviceID": "n1"}],
    }
    nodes, clients = mapper.map_devices(
        {"devices": [None, 5, "x", [], weird_node, weird_client]},
        {},
        include_clients=True,
    )
    assert len(nodes) == 1
    assert nodes[0].ip_address is None and nodes[0].mac is None
    # One client holding two connections is still counted once.
    assert nodes[0].client_count == 1
    assert len(clients) == 1 and clients[0].name == "aa:aa:aa:aa:aa:aa"


def test_nodetype_non_string_is_client() -> None:
    """A non-string nodeType does not make a device a node."""
    dev = client_device(1, "n1")
    dev["nodeType"] = 5
    nodes, clients = mapper.map_devices({"devices": [dev]}, {}, include_clients=True)
    assert nodes == () and len(clients) == 1


def test_item_cap() -> None:
    """Only the first 1000 list items are considered."""
    devices = [client_device(i % 200, "n1") for i in range(1500)]
    for i, dev in enumerate(devices):
        dev["knownInterfaces"] = [
            {"macAddress": f"00:00:00:00:{i // 256:02X}:{i % 256:02X}"}
        ]
    _, clients = mapper.map_devices({"devices": devices}, {}, include_clients=True)
    assert len(clients) == 1000
    fw = mapper.map_firmware(
        {"firmwareUpdateStatus": [{"deviceUUID": f"d{i}"} for i in range(1500)]}
    )
    assert len(fw) == 1000
    bh = mapper.map_backhaul(
        {"backhaulDevices": [{"deviceUUID": f"d{i}"} for i in range(1500)]}
    )
    assert len(bh) == 1000


# firmware / stats -----------------------------------------------------------


def test_firmware_mapping() -> None:
    """Firmware entries expose available version and pending flag."""
    result = mapper.map_firmware(
        {
            "firmwareUpdateStatus": [
                {
                    "deviceUUID": "n1",
                    "availableUpdate": {"firmwareVersion": "2.0"},
                    "pendingOperation": {"operation": "Downloading"},
                },
                {"deviceUUID": "n2", "availableUpdate": "x", "pendingOperation": "x"},
                {"deviceUUID": "n3"},
                {"availableUpdate": {"firmwareVersion": "3"}},
            ]
        }
    )
    assert set(result) == {"n1", "n2", "n3"}
    assert result["n1"].available_version == "2.0"
    assert result["n1"].update_pending is True
    assert result["n2"].available_version is None
    assert result["n2"].update_pending is False


@pytest.mark.parametrize("bad", HOSTILE)
def test_firmware_hostile(bad: Any) -> None:
    """Hostile container values yield nothing."""
    assert mapper.map_firmware({"firmwareUpdateStatus": bad}) == {}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("12.5", 12.5),
        (7, 7.0),
        (0.5, 0.5),
        (True, None),
        ("abc", None),
        ("", None),
        (None, None),
        ([], None),
    ],
)
def test_stats_numbers(raw: Any, expected: float | None) -> None:
    """Numeric parsing accepts numbers and numeric strings only."""
    stats = mapper.map_stats({"CPULoad": raw, "MemoryLoad": raw})
    assert stats.cpu_load == expected
    assert stats.memory_load == expected


def test_stats_missing() -> None:
    """Missing stats are None."""
    stats = mapper.map_stats({})
    assert stats.cpu_load is None and stats.memory_load is None


# real MX2000 1.1.x firmware shape: no nodeType, nodes are Infrastructure ------


def _infra(device_id: str, serial: str, name: str, *, authority: bool = False) -> dict:
    return {
        "deviceID": device_id,
        "friendlyName": name,
        "isAuthority": authority,
        "knownMACAddresses": [f"AA:BB:CC:00:00:{serial[-2:]}"],
        "connections": [{"ipAddress": "192.0.2.5"}],
        "properties": [{"name": "userDeviceName", "value": name}],
        "model": {"deviceType": "Infrastructure", "modelNumber": "MX2000"},
        "unit": {"serialNumber": serial, "firmwareVersion": "1.1.7"},
    }


def test_infrastructure_nodes_without_node_type() -> None:
    """Four Infrastructure devices become four nodes; clients stay clients."""
    phone = {
        "deviceID": "p1",
        "knownMACAddresses": ["11:22:33:44:55:66"],
        "connections": [],
        "model": {"deviceType": "Phone"},
        "unit": {},
    }
    output = {
        "devices": [
            _infra("a", "S1", "Hall"),
            phone,
            _infra("b", "S2", "Dining"),
            _infra("c", "S3", "Study"),
            _infra("d", "S4", "Loft"),
        ]
    }
    nodes, clients = mapper.map_devices(
        output, {}, include_clients=True, primary_serial="S2"
    )
    assert [n.serial for n in nodes] == ["S1", "S2", "S3", "S4"]
    assert [n.role for n in nodes] == [
        NodeRole.CHILD,
        NodeRole.PRIMARY,
        NodeRole.CHILD,
        NodeRole.CHILD,
    ]
    assert [n.name for n in nodes] == ["Hall", "Dining", "Study", "Loft"]
    assert len(clients) == 1


def test_infrastructure_primary_from_authority_flag() -> None:
    """Without a known serial, isAuthority marks the primary."""
    output = {
        "devices": [_infra("a", "S1", "A"), _infra("b", "S2", "B", authority=True)]
    }
    nodes, _ = mapper.map_devices(output, {}, include_clients=False)
    assert [n.role for n in nodes] == [NodeRole.CHILD, NodeRole.PRIMARY]


def test_infrastructure_without_serial_is_dropped() -> None:
    """An Infrastructure device with no unit serial is not a mesh node."""
    dev = _infra("a", "S1", "A")
    dev["unit"] = {}
    nodes, clients = mapper.map_devices({"devices": [dev]}, {}, include_clients=True)
    assert (nodes, clients) == ((), ())


def test_wireless_counts_hostile_and_valid() -> None:
    """Only well-formed per-node entries are counted."""
    out = {
        "nodeWirelessConnections": [
            {"deviceID": "n1", "connections": [{}, "x", {}]},
            {"deviceID": "n2", "connections": None},
            {"connections": [{}]},
            "junk",
        ]
    }
    assert mapper.map_wireless_counts(out) == {"n1": 2, "n2": 0}
    assert mapper.map_wireless_counts({"nodeWirelessConnections": 5}) == {}
    assert mapper.map_wireless_counts({}) == {}


# channel scan and speed check -------------------------------------------------


def _speed_item(
    result_id: int,
    code: str = "Success",
    *,
    down: object = 92000,
    up: object = 95000,
    latency: object = 3,
    timestamp: object = "2026-11-27T08:46:00Z",
) -> dict[str, Any]:
    return {
        "timestamp": timestamp,
        "speedTestResult": {
            "resultID": result_id,
            "exitCode": code,
            "downloadBandwidth": down,
            "uploadBandwidth": up,
            "latency": latency,
            "serverID": "42",
        },
    }


def test_channel_scan_flag() -> None:
    """Only a real boolean counts as a scan state."""
    assert mapper.map_channel_scan({"isRunning": True}) is True
    assert mapper.map_channel_scan({"isRunning": False}) is False
    for bad in HOSTILE:
        assert mapper.map_channel_scan({"isRunning": bad}) is (
            bad if isinstance(bad, bool) else None
        )
    assert mapper.map_channel_scan({}) is None


def _channels(*radios: dict[str, Any]) -> tuple[RadioChannel, ...]:
    entry = {"deviceID": "n", "channels": list(radios)}
    return mapper.map_selected_channels({"selectedChannels": [entry]})["n"]


def test_selected_channels_per_radio() -> None:
    """Channels are keyed by node; a second radio of a band gets its own index."""
    assert _channels(
        {"band": "2.4GHz", "channel": 11},
        {"band": "5GHz", "channel": 44},
        {"band": "5GHz", "channel": 149},
    ) == (
        RadioChannel("2.4GHz", 11),
        RadioChannel("5GHz", 44),
        RadioChannel("5GHz", 149, 2),
    )


def test_radio_without_a_channel_does_not_shift_the_next() -> None:
    """A first radio on channel 0 (automatic) keeps its place in the order."""
    assert _channels(
        {"band": "5GHz", "channel": 0}, {"band": "5GHz", "channel": 149}
    ) == (RadioChannel("5GHz", 149, 2),)


@pytest.mark.parametrize("bad", [*HOSTILE, 0, -1, 234, 11.5, float("nan"), 10**400])
def test_selected_channels_hostile(bad: Any) -> None:
    """Bad lists, nodes, bands and numbers never become a channel."""
    assert mapper.map_selected_channels({"selectedChannels": bad}) == {}
    assert mapper.map_selected_channels({"selectedChannels": [bad]}) == {}
    assert _channels({"band": bad, "channel": 11}) == ()
    expected = (RadioChannel("5GHz", 1),) if bad == 1 and bad is not True else ()
    assert _channels({"band": "5GHz", "channel": bad}) == expected


def test_selected_channels_are_capped() -> None:
    """An endless radio list is cut off."""
    assert len(_channels(*[{"band": "5GHz", "channel": 36}] * 500)) == 8


HEARD_DEVICES = {
    "devices": [
        {
            "deviceID": "n",
            "nodeType": "Slave",
            "knownMACAddresses": ["00:11:22:33:44:55"],
        },
        {"deviceID": "client", "knownMACAddresses": ["00:11:22:33:44:66"]},
    ]
}


def _heard(*items: Any) -> dict[str, tuple[RadioChannel, ...]]:
    output = {"nodeNeighborDevices": [{"deviceUUID": "w", "neighborNodes": [*items]}]}
    return mapper.map_heard_channels(output, HEARD_DEVICES)


def _sighting(channel: Any, mac: Any = "00:11:22:33:44:55") -> dict[str, Any]:
    return {"macAddress": mac, "channel": channel}


def test_heard_channels_match_a_node_by_its_address() -> None:
    """The first byte differs per radio; clients and strangers do not count."""
    assert _heard(
        _sighting(7),
        _sighting(44, "02:11:22:33:44:55"),
        _sighting(1, "00:11:22:33:44:66"),
        _sighting(1, "00:11:22:33:44:77"),
    ) == {"n": (RadioChannel("2.4GHz", 7), RadioChannel("5GHz", 44))}


def test_heard_channels_that_disagree_are_left_out() -> None:
    """Two channels on one band cannot both be right."""
    assert _heard(_sighting(7), _sighting(44), _sighting(36)) == {
        "n": (RadioChannel("2.4GHz", 7),)
    }


@pytest.mark.parametrize(
    "bad", [*(h for h in HOSTILE if h != 1), 0, 20, 178, -1, float("nan"), 10**400]
)
def test_heard_channels_hostile(bad: Any) -> None:
    """Bad lists, addresses and numbers never become a channel."""
    assert _heard(_sighting(bad), _sighting(7, bad), bad) == {}
    assert mapper.map_heard_channels({"nodeNeighborDevices": bad}, HEARD_DEVICES) == {}
    assert mapper.map_heard_channels({}, {"devices": [bad]}) == {}


def test_heard_channels_are_not_used_beside_a_6_ghz_radio() -> None:
    """A number such as 5 may be 2.4 or 6 GHz there, so nothing is guessed."""
    node = Node("n", "S", "Office", "MX", NodeRole.CHILD, online=True)
    heard = {"n": (RadioChannel("2.4GHz", 5),)}
    assert mapper.with_heard_channels((node,), heard)[0].heard_channels == heard["n"]
    tri_band = replace(node, device_id="p", channels=(RadioChannel("6GHz", 5),))
    assert mapper.with_heard_channels((node, tri_band), heard) == (node, tri_band)


def test_speed_test_none_when_nothing_usable() -> None:
    """Both answers missing means the feature is unknown."""
    assert mapper.map_speed_test(None, None) is None


def test_speed_test_idle_with_latest_result() -> None:
    """Kbps become Mbps and the newest finished result wins."""
    state = mapper.map_speed_test(
        {},
        {
            "healthCheckResults": [
                _speed_item(7, down=50000),
                _speed_item(9),
                _speed_item(8, "AbortedByUser"),
            ]
        },
    )
    assert state is not None
    assert state.running is False
    latest = state.latest
    assert latest is not None
    assert latest.result_id == 9
    assert (latest.download_mbps, latest.upload_mbps, latest.latency_ms) == (
        92.0,
        95.0,
        3.0,
    )
    assert latest.success
    assert latest.timestamp is not None
    assert latest.timestamp.tzinfo is not None
    assert latest.server_id == "42"


def test_speed_test_running_hides_pending_result() -> None:
    """A NotAvailable item is a run in progress, never the latest result."""
    pending = _speed_item(10, "NotAvailable", down=0, up=0, latency=0)
    state = mapper.map_speed_test(
        pending, {"healthCheckResults": [pending, _speed_item(9)]}
    )
    assert state is not None
    assert state.running is True
    assert state.latest is not None
    assert state.latest.result_id == 9
    unavailable = mapper.map_speed_test(_speed_item(11, "Unavailable"), None)
    assert unavailable is not None
    assert unavailable.running is True
    assert unavailable.latest is None


def test_speed_test_failure_and_naive_timestamp() -> None:
    """A failed run keeps its exit code; naive timestamps are read as UTC."""
    state = mapper.map_speed_test(
        None,
        {
            "healthCheckResults": [
                _speed_item(
                    3, "SpeedTestExecutionError", timestamp="2026-11-27T08:46:00"
                )
            ]
        },
    )
    assert state is not None
    assert state.latest is not None
    assert not state.latest.success
    assert state.latest.exit_code == "SpeedTestExecutionError"
    assert state.latest.timestamp is not None
    assert state.latest.timestamp.utcoffset() is not None


@pytest.mark.parametrize("bad", HOSTILE)
def test_speed_test_hostile_values(bad: Any) -> None:
    """Hostile field values never raise and never leak through."""
    item = _speed_item(1, bad, down=bad, up=bad, latency=bad, timestamp=bad)
    state = mapper.map_speed_test(item, {"healthCheckResults": [item, bad]})
    assert state is not None
    if state.latest is not None:
        assert state.latest.timestamp is None
    mapper.map_speed_test({"speedTestResult": bad}, {"healthCheckResults": bad})


def test_speed_test_bad_timestamp_and_result_id() -> None:
    """An unparsable timestamp or missing id leaves those fields empty."""
    item = _speed_item(1, timestamp="not a date")
    del item["speedTestResult"]["resultID"]
    state = mapper.map_speed_test({}, {"healthCheckResults": [item]})
    assert state is not None
    assert state.latest is not None
    assert state.latest.result_id is None
    assert state.latest.timestamp is None


# parent node and IPv6 --------------------------------------------------------


def _uplinks(*parents: str | None) -> dict[str, Any]:
    return {
        "backhaulDevices": [
            {"deviceUUID": f"n{i}", "parentIPAddress": ip}
            for i, ip in enumerate(parents, start=2)
            if ip
        ]
    }


def test_parent_comes_from_backhaul_ip_when_router_leaves_it_empty() -> None:
    """The router leaves parentDeviceID empty, so the uplink IP names the parent."""
    nodes, _ = mapper.map_devices(
        {
            "devices": [
                node_device("n1", "SER1", "Master", "A", ip="192.0.2.1"),
                node_device("n2", "SER2", "Slave", "B", ip="192.0.2.2"),
                node_device("n3", "SER3", "Slave", "C", ip="192.0.2.3"),
            ]
        },
        mapper.map_backhaul(_uplinks("192.0.2.1", "192.0.2.2")),
        include_clients=False,
    )
    assert nodes[1].parent_device_id == "n1"
    assert nodes[2].parent_device_id == "n2"
    assert nodes[0].parent_device_id is None


def test_parent_falls_back_to_primary() -> None:
    """An unknown or missing uplink means the primary, when there is one."""
    devices = [
        node_device("n1", "SER1", "Master", "A", ip=""),
        node_device("n2", "SER2", "Slave", "B", ip="192.0.2.2"),
        node_device("n3", "SER3", "Slave", "C", ip="192.0.2.3"),
    ]
    nodes, _ = mapper.map_devices(
        {"devices": devices},
        mapper.map_backhaul(_uplinks("10.9.9.9", None)),
        include_clients=False,
    )
    assert nodes[1].parent_device_id == "n1"
    assert nodes[2].parent_device_id == "n1"  # no uplink data at all
    headless, _ = mapper.map_devices(
        {"devices": devices[1:]}, {}, include_clients=False
    )
    assert headless[0].parent_device_id is None  # no primary to fall back on


def test_parent_is_not_guessed_for_offline_or_self() -> None:
    """Offline nodes have no uplink and a node is never its own parent."""
    nodes, _ = mapper.map_devices(
        {
            "devices": [
                node_device("n1", "SER1", "Master", "A", ip="192.0.2.1"),
                node_device("n2", "SER2", "Slave", "B", connected=False),
                node_device("n3", "SER3", "Slave", "C", ip="192.0.2.3"),
            ]
        },
        mapper.map_backhaul(_uplinks(None, "192.0.2.3")),
        include_clients=False,
    )
    assert nodes[1].parent_device_id is None
    assert nodes[2].parent_device_id == "n1"


def test_node_ipv6_address() -> None:
    """The node's IPv6 address is mapped when the connection carries one."""
    nodes, _ = mapper.map_devices(
        {
            "devices": [
                node_device("n1", "SER1", "Master", "A", ipv6="2001:db8::1"),
                node_device("n2", "SER2", "Slave", "B"),
            ]
        },
        {},
        include_clients=False,
    )
    assert nodes[0].ipv6_address == "2001:db8::1"
    assert nodes[1].ipv6_address is None


def test_stats_online_since() -> None:
    """Uptime seconds become a boot timestamp anchored at ``now``."""
    now = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    stats = mapper.map_stats({"uptimeSeconds": 86400}, now)
    assert stats.online_since == datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize("raw", [None, "x", -5, True, []])
def test_stats_online_since_invalid(raw: Any) -> None:
    """Missing or invalid uptime leaves the boot time unknown."""
    assert mapper.map_stats({"uptimeSeconds": raw}).online_since is None


# non-finite and oversized numbers ---------------------------------------------

NON_FINITE: list[Any] = [
    float("nan"),
    float("inf"),
    float("-inf"),
    "NaN",
    "Infinity",
    "-Infinity",
    "1e999",
    10**400,
    "9" * 400,
]


@pytest.mark.security
@pytest.mark.parametrize("raw", NON_FINITE)
def test_non_finite_numbers_are_unknown(raw: Any) -> None:
    """NaN, infinity and numbers too large for a float map to None."""
    stats = mapper.map_stats({"CPULoad": raw, "MemoryLoad": raw, "uptimeSeconds": raw})
    assert stats.cpu_load is None
    assert stats.memory_load is None
    assert stats.online_since is None


@pytest.mark.security
@pytest.mark.parametrize("raw", [*NON_FINITE, 1e300, 10**30])
def test_hostile_numbers_never_break_a_refresh(raw: Any) -> None:
    """Every numeric field maps without raising, whatever the router sends."""
    now = datetime(2026, 12, 16, tzinfo=UTC)
    stats = mapper.map_stats({"uptimeSeconds": raw}, now)
    assert stats.online_since is None
    links = mapper.map_backhaul(
        {
            "backhaulDevices": [
                {
                    "deviceUUID": "node-2",
                    "speedMbps": raw,
                    "wirelessConnectionInfo": {"stationRSSI": raw},
                }
            ]
        }
    )
    assert "node-2" in links
    firmware = mapper.map_firmware(
        {
            "firmwareUpdateStatus": [
                {"deviceUUID": "node-2", "pendingOperation": {"progressPercent": raw}}
            ]
        }
    )
    assert firmware["node-2"].progress_percent in (None, 0, 100)
    speed = mapper.map_speed_test(
        {
            "speedTestResult": {
                "exitCode": "Success",
                "resultID": raw,
                "latency": raw,
                "downloadBandwidth": raw,
            }
        },
        None,
    )
    assert speed is not None


def test_uptime_at_the_bound_is_kept() -> None:
    """A long but plausible uptime still gives a boot time."""
    now = datetime(2026, 12, 16, tzinfo=UTC)
    stats = mapper.map_stats({"uptimeSeconds": 10 * 365 * 24 * 3600}, now)
    assert stats.online_since is not None
    assert stats.online_since.year == 2016

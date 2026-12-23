"""End-to-end tests for an emulated MAX-STREAM MR7350 hub."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.ha_linksys_routers.const import DOMAIN
from custom_components.ha_linksys_routers.coordinator import LinksysCoordinator
from tests.emulator.server import MR_SERIAL, PRIMARY_SERIAL, Emulator


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> LinksysCoordinator:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


def _entity_id(hass: HomeAssistant, domain: str, key: str, serial: str = MR_SERIAL):
    return er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{serial}_{key}")


async def test_mr7350_entities(hass: HomeAssistant, mr_entry: MockConfigEntry) -> None:
    """A single-node bridge-mode MR7350 gets port, setting and uptime entities."""
    await _setup(hass, mr_entry)
    expected = {
        "wan_port": "1gbps",
        "lan_port_1": "no_link",
        "lan_port_2": "no_link",
        "lan_port_3": "no_link",
        "lan_port_4": "100mbps",
    }
    for key, state in expected.items():
        entity_id = _entity_id(hass, "sensor", key)
        assert entity_id is not None, key
        assert hass.states.get(entity_id).state == state
    assert _entity_id(hass, "sensor", "lan_port_5") is None
    guest = _entity_id(hass, "binary_sensor", "guest_network")
    upnp = _entity_id(hass, "binary_sensor", "upnp")
    assert hass.states.get(guest).state == "off"
    assert hass.states.get(upnp).state == "on"
    mode = _entity_id(hass, "sensor", "operating_mode")
    assert hass.states.get(mode).state == "bridge"
    nodes = _entity_id(hass, "sensor", "mesh_node_count")
    assert hass.states.get(nodes).state == "1"


async def test_mr7350_has_no_load_sensors(
    hass: HomeAssistant, mr_entry: MockConfigEntry
) -> None:
    """The MR7350 reports uptime only, so no CPU or memory sensor is created."""
    await _setup(hass, mr_entry)
    assert _entity_id(hass, "sensor", "online_since") is not None
    assert _entity_id(hass, "sensor", "cpu_load") is None
    assert _entity_id(hass, "sensor", "memory_load") is None


async def test_mr7350_device_uses_the_marketing_name(
    hass: HomeAssistant, mr_entry: MockConfigEntry
) -> None:
    """The hub device shows the catalog name; the identifier stays the serial."""
    await _setup(hass, mr_entry)
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, MR_SERIAL), mr_entry.entry_id
    )
    assert device is not None
    assert device.model == "MR7350 MAX-STREAM AX1800 (primary node)"
    assert device.manufacturer == "Linksys"


async def test_mr7350_port_state_follows_the_router(
    hass: HomeAssistant, mr_entry: MockConfigEntry, mr_emulator: Emulator
) -> None:
    """A cable plugged in later shows on the next refresh."""
    coordinator = await _setup(hass, mr_entry)
    mr_emulator.ports = {
        "wanPortConnection": "None",
        "lanPortConnections": ["1Gbps", "None", "None", "100Mbps"],
    }
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    wan = _entity_id(hass, "sensor", "wan_port")
    lan1 = _entity_id(hass, "sensor", "lan_port_1")
    assert hass.states.get(wan).state == "no_link"
    assert hass.states.get(lan1).state == "1gbps"


async def test_mr7350_diagnostics(
    hass: HomeAssistant,
    mr_entry: MockConfigEntry,
    hass_client: ClientSessionGenerator,
) -> None:
    """Diagnostics name the family and ports but no identifier."""
    await _setup(hass, mr_entry)
    data = await get_diagnostics_for_config_entry(hass, hass_client, mr_entry)
    assert data["family"] == "max_stream_mr"
    assert data["ethernet_ports"]["lan"][3] == "100mbps"
    assert data["settings"] == {
        "guest_enabled": False,
        "upnp_enabled": True,
        "dfs_supported": None,
        "dfs_enabled": None,
    }
    text = repr(data)
    for secret in ("example-password", "127.0.0.1", MR_SERIAL, "AA:BB:CC"):
        assert secret not in text


async def test_velop_hub_has_no_port_or_setting_entities(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """A hub that advertises neither service keeps its previous entity set."""
    await _setup(hass, mock_entry)
    for domain, key in (
        ("sensor", "wan_port"),
        ("sensor", "lan_port_1"),
        ("binary_sensor", "guest_network"),
        ("binary_sensor", "upnp"),
    ):
        assert _entity_id(hass, domain, key, PRIMARY_SERIAL) is None

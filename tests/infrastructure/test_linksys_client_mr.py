"""Client tests for the optional MR-series reads (ports, guest Wi-Fi, UPnP)."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Sequence

import aiohttp
import pytest

from custom_components.ha_linksys_routers.domain.models import (
    EthernetPorts,
    HubIdentity,
    HubSettings,
)
from custom_components.ha_linksys_routers.infrastructure.linksys_client import (
    LinksysClient,
)
from custom_components.ha_linksys_routers.infrastructure.transport import (
    JNAP_BASE,
    JnapAction,
    JnapResponse,
    JnapTransport,
)
from tests.emulator.server import MR_SERIAL, MR_SERVICES, PASSWORD, Emulator, mr7350

PORTS = f"{JNAP_BASE}router/GetEthernetPortConnections"
IDENTITY = HubIdentity(MR_SERIAL, "MR73", "1.1.7", services=frozenset(MR_SERVICES))


@pytest.fixture
async def session() -> AsyncGenerator[aiohttp.ClientSession]:
    """Yield a real aiohttp client session."""
    async with aiohttp.ClientSession() as sess:
        yield sess


@pytest.fixture
async def emulator() -> AsyncGenerator[Emulator]:
    """Yield an MR7350 emulator."""
    emu = mr7350()
    await emu.start()
    yield emu
    await emu.stop()


def client_for(session: aiohttp.ClientSession, emu: Emulator) -> LinksysClient:
    """Build a client wired to the emulator."""
    return LinksysClient(
        JnapTransport(session, "127.0.0.1", emu.port, use_ssl=False, password=PASSWORD)
    )


def _called(emu: Emulator, name: str) -> int:
    return sum(1 for called, _ in emu.calls if called == name)


async def test_fast_reads_the_ports(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """An advertised ports read is part of the fast transaction."""
    fast = await client_for(session, emulator).async_fetch_fast(IDENTITY)
    assert fast.ports == EthernetPorts(
        wan="1gbps", lan=("no_link", "no_link", "no_link", "100mbps")
    )
    assert [n.model for n in fast.nodes] == ["MR73"]


async def test_fast_skips_an_unadvertised_read(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """With no matching service the action is never sent."""
    bare = HubIdentity(MR_SERIAL, "MR73", "1.1.7")
    fast = await client_for(session, emulator).async_fetch_fast(bare)
    assert fast.ports is None
    assert _called(emulator, "router/GetEthernetPortConnections") == 0


async def test_unknown_action_is_remembered(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """An advertised action the router rejects is not sent again."""
    emulator.ports = None
    client = client_for(session, emulator)
    assert (await client.async_fetch_fast(IDENTITY)).ports is None
    assert (await client.async_fetch_fast(IDENTITY)).ports is None
    assert _called(emulator, "router/GetEthernetPortConnections") == 1


async def test_slow_reads_the_settings(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """Guest Wi-Fi and UPnP come back as read-only settings."""
    slow = await client_for(session, emulator).async_fetch_slow(IDENTITY)
    assert slow.settings == HubSettings(
        guest_enabled=False,
        upnp_enabled=True,
        upnp_users_can_configure=True,
        upnp_users_can_disable_wan=False,
    )
    assert slow.stats.cpu_load is None
    assert slow.stats.memory_load is None
    assert slow.stats.online_since is not None


async def test_slow_with_one_setting_unknown(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """A router that lacks one setting still reports the other."""
    emulator.guest_enabled = None
    slow = await client_for(session, emulator).async_fetch_slow(IDENTITY)
    assert slow.settings == HubSettings(
        guest_enabled=None,
        upnp_enabled=True,
        upnp_users_can_configure=True,
        upnp_users_can_disable_wan=False,
    )


async def test_slow_without_any_setting(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """No setting at all gives None rather than an empty object."""
    emulator.guest_enabled = None
    emulator.upnp_enabled = None
    assert (
        await client_for(session, emulator).async_fetch_slow(IDENTITY)
    ).settings is None


class _Scripted:
    """Transport that answers a transaction with scripted responses."""

    def __init__(self, responses: Sequence[JnapResponse]) -> None:
        self.responses = list(responses)

    async def async_transaction(
        self, actions: Sequence[JnapAction], *, authenticated: bool = True
    ) -> list[JnapResponse]:
        return self.responses


async def test_failed_optional_read_is_tolerated_and_retried() -> None:
    """A failing (not unknown) optional read gives None and is tried again."""
    ok = JnapResponse("OK", {})
    failing = JnapResponse("ErrorSomething", {})
    client = LinksysClient(_Scripted([ok, ok, failing, failing]))  # type: ignore[arg-type]
    assert (await client.async_fetch_slow(IDENTITY)).settings is None
    assert client._optional(IDENTITY, PORTS, "router/Router") is not None

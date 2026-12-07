"""Shared fixtures."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ha_linksys_routers.application.credentials import (
    async_encrypt_connection,
)
from custom_components.ha_linksys_routers.const import (
    CONFIG_ENTRY_MINOR_VERSION,
    DOMAIN,
)
from custom_components.ha_linksys_routers.domain.models import ConnectionSettings
from tests.emulator.server import (
    MR_SERIAL,
    PASSWORD,
    PRIMARY_SERIAL,
    Emulator,
    mr7350,
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Allow loading the integration from custom_components."""


@pytest.fixture(autouse=True)
def allow_loopback(socket_enabled: None) -> Generator[None]:
    """Let tests talk to the localhost emulator and bypass the host guard."""
    with patch(
        "custom_components.ha_linksys_routers.config_flow.validate_host",
        side_effect=lambda h: h.strip(),
    ):
        yield


@pytest.fixture(autouse=True)
def no_retry_delay() -> Generator[None]:
    """Repeat a failed read at once instead of waiting a second."""
    with patch(
        "custom_components.ha_linksys_routers.infrastructure.transport.RETRY_DELAY", 0
    ):
        yield


@pytest.fixture
async def emulator() -> AsyncGenerator[Emulator]:
    """Run a router-mode three-node emulator."""
    emu = Emulator()
    await emu.start()
    yield emu
    await emu.stop()


@pytest.fixture
async def entry_data(hass: HomeAssistant, emulator: Emulator) -> dict[str, object]:
    """Config entry data pointing at the emulator (host, port, password encrypted)."""
    return await async_encrypt_connection(
        hass,
        ConnectionSettings(
            host="127.0.0.1",
            port=emulator.port,
            use_ssl=False,
            verify_ssl=False,
            password=PASSWORD,
        ),
    )


@pytest.fixture
def mock_entry(entry_data: dict[str, object]) -> MockConfigEntry:
    """A config entry for the emulator hub."""
    return MockConfigEntry(
        domain=DOMAIN,
        data=entry_data,
        minor_version=CONFIG_ENTRY_MINOR_VERSION,
        unique_id=PRIMARY_SERIAL,
        title="Linksys MX2000 5678",
    )


@pytest.fixture
async def mr_emulator() -> AsyncGenerator[Emulator]:
    """Run a bridge-mode MR7350 emulator."""
    emu = mr7350()
    await emu.start()
    yield emu
    await emu.stop()


@pytest.fixture
async def mr_entry(hass: HomeAssistant, mr_emulator: Emulator) -> MockConfigEntry:
    """A config entry for the MR7350 emulator."""
    data = await async_encrypt_connection(
        hass,
        ConnectionSettings(
            host="127.0.0.1",
            port=mr_emulator.port,
            use_ssl=False,
            verify_ssl=False,
            password=PASSWORD,
        ),
    )
    return MockConfigEntry(
        domain=DOMAIN,
        data=data,
        minor_version=CONFIG_ENTRY_MINOR_VERSION,
        unique_id=MR_SERIAL,
        title="Linksys MR7350 0001",
    )

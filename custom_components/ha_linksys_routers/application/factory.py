"""Composition helpers that build the hub adapter from configuration."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers.aiohttp_client import async_get_clientsession

from ..infrastructure.linksys_client import LinksysClient
from ..infrastructure.transport import JnapTransport

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from ..domain.ports import HubPort


def create_client(
    hass: HomeAssistant,
    host: str,
    port: int,
    *,
    use_ssl: bool,
    verify_ssl: bool = False,
    password: str,
    fingerprint: str | None = None,
) -> HubPort:
    """Return a hub adapter.

    The certificate is verified only when ``verify_ssl`` is set (for example
    behind a reverse proxy with a valid certificate); the router itself uses a
    self-signed one, so verification is off by default. A ``fingerprint`` pins
    that certificate instead: any other certificate is refused.
    """
    session = async_get_clientsession(hass, verify_ssl=use_ssl and verify_ssl)
    transport = JnapTransport(
        session,
        host,
        port,
        use_ssl=use_ssl,
        password=password,
        fingerprint=None if verify_ssl else fingerprint,
    )
    return LinksysClient(transport)

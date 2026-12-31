"""Use case: validate a hub and list its mesh nodes for the setup flow."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..const import PROBE_TIMEOUT_SECONDS
from ..domain.errors import ConnectionTimeoutError
from ..infrastructure.tls import async_fetch_fingerprint, probe_context

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from ..domain.models import HubIdentity, Node
    from ..domain.ports import HubPort


@dataclass(frozen=True, slots=True)
class OnboardingResult:
    """What the setup flow learns from a reachable, authenticated hub."""

    identity: HubIdentity
    nodes: tuple[Node, ...]


async def async_probe_hub(client: HubPort) -> OnboardingResult:
    """Check identity, credentials, then read the mesh nodes.

    The whole probe is bounded, so a slow or half-dead hub cannot hold the
    setup form open for the sum of every request timeout and retry.

    Raises:
        LinksysError: Any domain error describing why the hub cannot be used.

    """
    try:
        async with asyncio.timeout(PROBE_TIMEOUT_SECONDS):
            identity = await client.async_get_identity()
            await client.async_validate_credentials()
            fast = await client.async_fetch_fast(identity)
    except TimeoutError as exc:
        raise ConnectionTimeoutError(
            f"no complete answer within {PROBE_TIMEOUT_SECONDS} seconds"
        ) from exc
    return OnboardingResult(identity=identity, nodes=fast.nodes)


async def async_pin_certificate(hass: HomeAssistant, host: str, port: int) -> str:
    """Return the fingerprint of the certificate ``host`` presents now.

    This is the trust-on-first-use step: the caller stores the value, and every
    later request, starting with the authenticated probe, must see it.

    The TLS context is built in the executor, never on the event loop.

    Raises:
        LinksysError: The host cannot be reached or does not speak TLS.

    """
    context = await hass.async_add_executor_job(probe_context)
    return await async_fetch_fingerprint(host, port, context)

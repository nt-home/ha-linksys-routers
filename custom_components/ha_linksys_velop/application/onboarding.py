"""Use case: validate a hub and list its mesh nodes for the setup flow."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..const import PROBE_TIMEOUT_SECONDS
from ..domain.errors import ConnectionTimeoutError

if TYPE_CHECKING:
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
        VelopError: Any domain error describing why the hub cannot be used.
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

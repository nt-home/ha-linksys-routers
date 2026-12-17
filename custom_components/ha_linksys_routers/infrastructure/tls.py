"""Read the certificate a hub presents, for trust-on-first-use pinning."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import hashlib
import socket
import ssl

from ..domain.errors import (
    CannotConnectError,
    ConnectionTimeoutError,
    HostNotFoundError,
)
from .transport import os_error_name

TIMEOUT = 5


def fingerprint_of(der: bytes) -> str:
    """Return the SHA-256 of a DER certificate as lowercase hex."""
    return hashlib.sha256(der).hexdigest()


@functools.cache
def probe_context() -> ssl.SSLContext:
    """Return the shared TLS context used only to read a router's certificate.

    Building a context loads system certificate stores and blocks, so the
    caller runs this in the executor; the result is cached for later probes.
    """
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # noqa: S504
    return context


async def async_fetch_fingerprint(host: str, port: int, context: ssl.SSLContext) -> str:
    """Return the fingerprint of the certificate ``host`` presents.

    The handshake deliberately skips verification: the point is to learn the
    router's own self-signed certificate. Nothing is sent over the connection,
    so no secret is exposed; the fingerprint is then pinned and checked on
    every later request, including the first authenticated one.

    Args:
        host: The validated host of the entry.
        port: The validated port of the entry.
        context: The context from :func:`probe_context`.

    Raises:
        CannotConnectError: The host cannot be reached or does not speak TLS.
    """
    try:
        async with asyncio.timeout(TIMEOUT):
            _, writer = await asyncio.open_connection(host, port, ssl=context)
    except TimeoutError as exc:
        raise ConnectionTimeoutError(f"no answer within {TIMEOUT} seconds") from exc
    except socket.gaierror as exc:
        raise HostNotFoundError(os_error_name(exc)) from exc
    except (OSError, ssl.SSLError) as exc:
        raise CannotConnectError(os_error_name(exc)) from exc
    try:
        ssl_object = writer.get_extra_info("ssl_object")
        der = ssl_object.getpeercert(binary_form=True) if ssl_object else None
    finally:
        writer.close()
        # The peer may reset a connection that never carried a request.
        with contextlib.suppress(OSError):
            await writer.wait_closed()
    if not der:
        raise CannotConnectError("the host presented no certificate")
    return fingerprint_of(der)

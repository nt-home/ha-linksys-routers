"""JNAP HTTP transport: framing, limits and result-code mapping."""

from __future__ import annotations

import asyncio
import base64
import errno
import json
import logging
import re
import socket
import ssl
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import aiohttp
from yarl import URL

from ..domain.errors import (
    AccountLockedError,
    CannotConnectError,
    CertificateMismatchError,
    ConnectionTimeoutError,
    HostNotFoundError,
    InvalidAuthError,
    JnapResultError,
    NotPrimaryNodeError,
    OperationInProgressError,
    UnknownActionError,
    UnsupportedDeviceError,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

_LOGGER = logging.getLogger(__name__)

JNAP_PATH = "/JNAP/"
JNAP_BASE = "http://linksys.com/jnap/"
ACTION_TRANSACTION = f"{JNAP_BASE}core/Transaction"
MAX_BODY_BYTES = 2 * 1024 * 1024
CONNECT_TIMEOUT = 5
TOTAL_TIMEOUT = 10
USERNAME = "admin"
# A reverse proxy answers 502/503/504 itself when its idle connection to the
# router was closed or the router restarted a moment ago; a read is repeated
# once, a write never.
RETRY_DELAY = 1.0
_GATEWAY_STATUSES = frozenset({502, 503, 504})

RESULT_OK = "OK"
RESULT_UNKNOWN_ACTION = "_ErrorUnknownAction"
_AUTH_RESULTS = frozenset({"_ErrorUnauthorized", "ErrorInvalidAdminPassword"})
_LOCK_RESULTS = frozenset({"ErrorAdminAccountLocked", "ErrorPasswordCheckDelayed"})
_IN_PROGRESS_RESULT = "ErrorAutoChannelSelectionAlreadyInProgress"
# A JNAP result code is a short identifier; anything else is not a JNAP answer
# and must never reach an error message, a log line or a repair placeholder.
_RESULT_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")
_MEDIA_TYPE_RE = re.compile(r"^[A-Za-z0-9.+-]{1,64}/[A-Za-z0-9.+-]{1,64}$")
# Redirect schemes named in an error; any other scheme is reported as "other".
_REDIRECT_SCHEMES = frozenset({"http", "https"})


class _TransientError(CannotConnectError):
    """A failure a repeated read may get past (dropped or gateway-refused)."""


@dataclass(frozen=True, slots=True)
class JnapAction:
    """One action inside a transaction."""

    action: str
    request: Mapping[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class JnapResponse:
    """The result of one action."""

    result: str
    output: Mapping[str, Any]

    @property
    def ok(self) -> bool:
        """Return True when the action succeeded."""
        return self.result == RESULT_OK


def raise_for_result(result: str) -> None:
    """Map a non-OK JNAP result code to a domain error."""
    if result == RESULT_OK:
        return
    if result in _AUTH_RESULTS:
        raise InvalidAuthError
    if result in _LOCK_RESULTS:
        raise AccountLockedError
    if result == RESULT_UNKNOWN_ACTION:
        raise UnknownActionError(result)
    if result == "ErrorDeviceNotInMasterMode":
        raise NotPrimaryNodeError
    if result == _IN_PROGRESS_RESULT:
        raise OperationInProgressError(result)
    raise JnapResultError(result)


class JnapTransport:
    """Send JNAP requests to one hub using a shared aiohttp session."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        *,
        use_ssl: bool,
        password: str | None,
        fingerprint: str | None = None,
    ) -> None:
        """Create a transport; the password is never logged or exposed."""
        self._session = session
        self._host = host
        self._port = port
        self._use_ssl = use_ssl
        # The certificate must hash to this value; the chain is then not checked.
        self._pin: aiohttp.Fingerprint | None = (
            aiohttp.Fingerprint(bytes.fromhex(fingerprint))
            if use_ssl and fingerprint
            else None
        )
        # One request in flight per hub: a small router CPU, and a refresh,
        # a reboot and a scan must not interleave their login attempts.
        self._lock = asyncio.Lock()
        self._auth = (
            "Basic " + base64.b64encode(f"{USERNAME}:{password}".encode()).decode()
            if password is not None
            else None
        )

    def __repr__(self) -> str:
        """Return a representation that excludes credentials."""
        return f"JnapTransport(port={self._port}, ssl={self._use_ssl})"

    def _url(self) -> str:
        """Return the JNAP endpoint of the configured, validated host only."""
        target = self._host
        if ":" in target:
            target = f"[{target}]"
        scheme = "https" if self._use_ssl else "http"
        return f"{scheme}://{target}:{self._port}{JNAP_PATH}"

    async def _post(
        self,
        action: str,
        body: object,
        *,
        authenticated: bool,
        read_only: bool,
    ) -> Any:
        """Send one request, repeating a read once after a transient failure.

        aiohttp repeats only idempotent methods after a dropped keep-alive
        connection, and every JNAP call is a POST. A read is safe to repeat
        (RFC 9110, section 9.2.2); a write such as a reboot is never repeated.
        """
        async with self._lock:
            try:
                return await self._send(action, body, authenticated=authenticated)
            except _TransientError as exc:
                if not read_only:
                    raise
                _LOGGER.debug("Repeating a read after: %s", exc)
            await asyncio.sleep(RETRY_DELAY)
            return await self._send(action, body, authenticated=authenticated)

    async def _send(
        self,
        action: str,
        body: object,
        *,
        authenticated: bool,
    ) -> Any:
        headers = {
            "Content-Type": "application/json",
            "Accept": "*/*",
            "X-JNAP-Action": action,
        }
        if authenticated and self._auth is not None:
            headers["X-JNAP-Authorization"] = self._auth
        timeout = aiohttp.ClientTimeout(total=TOTAL_TIMEOUT, connect=CONNECT_TIMEOUT)
        try:
            async with self._session.post(
                self._url(),
                json=body,
                headers=headers,
                timeout=timeout,
                allow_redirects=False,
                ssl=self._pin or True,  # True keeps the session's own setting
            ) as resp:
                if resp.status in (401, 403):
                    raise InvalidAuthError
                if resp.status in _GATEWAY_STATUSES:
                    raise _TransientError(_describe(resp))
                if resp.status != 200:
                    raise UnsupportedDeviceError(_describe(resp))
                content_type = _content_type(resp)
                raw = await _read_limited(resp)
        except TimeoutError as exc:
            raise ConnectionTimeoutError(
                f"no answer within {TOTAL_TIMEOUT} seconds"
            ) from exc
        except aiohttp.ServerFingerprintMismatch:
            # Fail closed, and keep both fingerprints and the host out of the text.
            raise CertificateMismatchError from None
        except aiohttp.ClientConnectorDNSError as exc:
            # A name that does not resolve is a DNS problem on the Home
            # Assistant side, not a router problem: report it distinctly.
            raise HostNotFoundError(_reason(exc)) from None
        except aiohttp.ClientError as exc:
            if isinstance(exc, _STALE_ERRORS) and not isinstance(
                exc, aiohttp.ClientConnectorError
            ):
                raise _TransientError(_reason(exc)) from None
            raise CannotConnectError(_reason(exc)) from None
        try:
            return json.loads(raw)
        except (ValueError, RecursionError) as exc:
            raise UnsupportedDeviceError(
                f"HTTP 200 but not JSON ({content_type})"
            ) from exc

    async def async_call(
        self,
        action: str,
        request: Mapping[str, Any] | None = None,
        *,
        authenticated: bool = True,
    ) -> Mapping[str, Any]:
        """Run one action and return its output, raising on a non-OK result."""
        data = await self._post(
            action,
            dict(request or {}),
            authenticated=authenticated,
            read_only=_is_read(action),
        )
        response = _parse_single(data)
        raise_for_result(response.result)
        return response.output

    async def async_transaction(
        self, actions: Sequence[JnapAction], *, authenticated: bool = True
    ) -> list[JnapResponse]:
        """Run several actions in one request, returning one response each."""
        body = [{"action": a.action, "request": dict(a.request or {})} for a in actions]
        data = await self._post(
            ACTION_TRANSACTION,
            body,
            authenticated=authenticated,
            read_only=all(_is_read(a.action) for a in actions),
        )
        return _parse_transaction(data, len(actions))


_STALE_ERRORS = (aiohttp.ServerDisconnectedError, aiohttp.ClientOSError)


def _is_read(action: str) -> bool:
    """Return True for a JNAP read: its name starts with ``Get``."""
    return action.rsplit("/", 1)[-1].startswith("Get")


def os_error_name(exc: BaseException) -> str:
    """Return a secret-free name for a low-level connection error.

    The operating-system text of a failed connect names the address and port
    (``Connect call failed ('192.0.2.1', 443)``), so only the symbolic errno
    (``ECONNREFUSED``) or the exception class is used.
    """
    if isinstance(exc, socket.gaierror):
        return "name resolution failed"
    if isinstance(exc, OSError) and not isinstance(exc, ssl.SSLError):
        code = exc.errno if isinstance(exc.errno, int) else None
        if code is not None and code in errno.errorcode:
            return errno.errorcode[code]
    return type(exc).__name__


def _reason(exc: aiohttp.ClientError) -> str:
    """Return a short, secret-free cause for a failed connection."""
    if isinstance(exc, aiohttp.ServerDisconnectedError):
        return "the server closed the connection"
    detail = os_error_name(getattr(exc, "os_error", exc))
    if isinstance(exc, aiohttp.ClientSSLError):
        return f"TLS error: {detail}"
    return detail


def _describe(resp: aiohttp.ClientResponse) -> str:
    """Describe an unexpected answer by HTTP status and content type only.

    The answering address, the ``Server`` header (text chosen by the device or
    a proxy) and a redirect's host are left out: they identify the network
    and are not safe to log.
    """
    text = f"HTTP {resp.status} ({_content_type(resp)})"
    if 300 <= resp.status < 400 and (location := resp.headers.get("Location")):
        try:
            target = URL(location)
        except ValueError:
            return f"{text}, redirects to a malformed address"
        if not target.is_absolute():
            return f"{text}, redirects to another path on the same host"
        if target.scheme in _REDIRECT_SCHEMES:
            return f"{text}, redirects to an {target.scheme} address"
        return f"{text}, redirects to another scheme"
    return text


def _content_type(resp: aiohttp.ClientResponse) -> str:
    """Return the media type of an answer, or ``unknown`` when malformed.

    The header is chosen by the device or a proxy, so only a plain
    ``type/subtype`` token reaches an error message.
    """
    media = resp.content_type
    return media if _MEDIA_TYPE_RE.fullmatch(media) else "unknown"


async def _read_limited(resp: aiohttp.ClientResponse) -> bytes:
    """Read a response body, rejecting anything over the size limit."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in resp.content.iter_chunked(64 * 1024):
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            raise UnsupportedDeviceError
        chunks.append(chunk)
    return b"".join(chunks)


def _result_of(data: Mapping[str, Any]) -> str:
    result = data.get("result", data.get("response"))
    if not isinstance(result, str) or not _RESULT_RE.fullmatch(result):
        raise UnsupportedDeviceError("the answer has no valid JNAP result code")
    return result


def _output_of(data: Mapping[str, Any]) -> Mapping[str, Any]:
    output = data.get("output", {})
    return output if isinstance(output, dict) else {}


def _parse_single(data: object) -> JnapResponse:
    if not isinstance(data, dict):
        raise UnsupportedDeviceError
    return JnapResponse(_result_of(data), _output_of(data))


def _parse_transaction(data: object, expected: int) -> list[JnapResponse]:
    if not isinstance(data, dict):
        raise UnsupportedDeviceError
    result = _result_of(data)
    raw = data.get("responses")
    if raw is None and isinstance(data.get("output"), dict):
        raw = data["output"].get("responses")
    if not isinstance(raw, list):
        # No per-action results: the top-level code is the only signal.
        raise_for_result(result)
        raise UnsupportedDeviceError("transaction answer has no results list")
    # The hub sets a generic top-level "Error" whenever any single action
    # fails, so the per-action results are authoritative.
    if len(raw) != expected:
        raise_for_result(result)
        raise UnsupportedDeviceError(
            f"transaction answered {len(raw)} results for {expected} actions"
        )
    responses: list[JnapResponse] = []
    for item in raw:
        if not isinstance(item, dict):
            raise UnsupportedDeviceError
        responses.append(JnapResponse(_result_of(item), _output_of(item)))
    return responses

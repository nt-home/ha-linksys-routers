"""Tests for the JNAP transport against the emulator and ad-hoc servers."""

from __future__ import annotations

import errno
import json
import socket
import ssl
from collections.abc import AsyncGenerator, Awaitable, Callable
from typing import Any
from unittest.mock import MagicMock, patch

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from custom_components.ha_linksys_routers.domain.errors import (
    AccountLockedError,
    CannotConnectError,
    ConnectionTimeoutError,
    HostNotFoundError,
    InvalidAuthError,
    JnapResultError,
    NotPrimaryNodeError,
    OperationInProgressError,
    UnknownActionError,
    UnsupportedDeviceError,
)
from custom_components.ha_linksys_routers.infrastructure import transport as tr
from custom_components.ha_linksys_routers.infrastructure.transport import (
    ACTION_TRANSACTION,
    JNAP_BASE,
    JnapAction,
    JnapResponse,
    JnapTransport,
    raise_for_result,
)
from tests.emulator.server import PASSWORD, Emulator

GET_INFO = f"{JNAP_BASE}core/GetDeviceInfo"
GET_DEVICES = f"{JNAP_BASE}devicelist/GetDevices"
WAN = f"{JNAP_BASE}router/GetWANStatus"


@pytest.fixture
async def session() -> AsyncGenerator[aiohttp.ClientSession]:
    """Yield a real aiohttp client session."""
    async with aiohttp.ClientSession() as sess:
        yield sess


def make(
    session: aiohttp.ClientSession,
    emulator: Emulator,
    password: str | None = PASSWORD,
) -> JnapTransport:
    """Build a transport aimed at the emulator."""
    return JnapTransport(
        session, "127.0.0.1", emulator.port, use_ssl=False, password=password
    )


def raw(emulator: Emulator, payload: object) -> None:
    """Make the emulator answer every request with this JSON payload."""
    emulator.raw_override = json.dumps(payload).encode()


# result mapping -------------------------------------------------------------


def test_raise_for_result_ok() -> None:
    """OK does not raise."""
    raise_for_result("OK")


@pytest.mark.parametrize(
    ("result", "exc"),
    [
        ("_ErrorUnauthorized", InvalidAuthError),
        ("ErrorInvalidAdminPassword", InvalidAuthError),
        ("ErrorAdminAccountLocked", AccountLockedError),
        ("ErrorPasswordCheckDelayed", AccountLockedError),
        ("_ErrorUnknownAction", UnknownActionError),
        ("ErrorDeviceNotInMasterMode", NotPrimaryNodeError),
        ("ErrorAutoChannelSelectionAlreadyInProgress", OperationInProgressError),
        ("_ErrorSomethingElse", JnapResultError),
    ],
)
def test_raise_for_result_mapping(result: str, exc: type[Exception]) -> None:
    """Each result code maps to its domain error."""
    with pytest.raises(exc) as info:
        raise_for_result(result)
    assert type(info.value) is exc
    if exc in (UnknownActionError, JnapResultError, OperationInProgressError):
        assert info.value.result == result  # type: ignore[attr-defined]


def test_jnap_response_ok() -> None:
    """The ok flag reflects the result."""
    assert JnapResponse("OK", {}).ok
    assert not JnapResponse("_Error", {}).ok


@pytest.mark.parametrize(
    ("result", "exc"),
    [
        ("_ErrorUnauthorized", InvalidAuthError),
        ("ErrorAdminAccountLocked", AccountLockedError),
        ("_ErrorUnknownAction", UnknownActionError),
        ("ErrorDeviceNotInMasterMode", NotPrimaryNodeError),
        ("ErrorOther", JnapResultError),
    ],
)
async def test_call_maps_results(
    session: aiohttp.ClientSession,
    emulator: Emulator,
    result: str,
    exc: type[Exception],
) -> None:
    """async_call and async_transaction raise mapped errors."""
    raw(emulator, {"result": result})
    client = make(session, emulator)
    with pytest.raises(exc):
        await client.async_call(GET_DEVICES)
    with pytest.raises(exc):
        await client.async_transaction([JnapAction(GET_DEVICES)])


# auth / headers -------------------------------------------------------------


async def test_authenticated_call(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """The right password authenticates; the header is sent."""
    out = await make(session, emulator).async_call(GET_DEVICES)
    assert out["devices"]
    assert emulator.calls[-1] == ("devicelist/GetDevices", True)


async def test_unauthenticated_call_sends_no_auth(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """authenticated=False omits credentials."""
    out = await make(session, emulator).async_call(GET_INFO, authenticated=False)
    assert out["modelNumber"] == "MX2000"
    assert emulator.calls == [("core/GetDeviceInfo", False)]


async def test_wrong_password(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """A wrong password yields InvalidAuthError or lock error."""
    client = make(session, emulator, "wrong-password")
    with pytest.raises(InvalidAuthError):
        await client.async_call(GET_DEVICES)
    emulator.locked = True
    with pytest.raises(AccountLockedError):
        await client.async_call(GET_DEVICES)


async def test_no_password_never_sends_auth(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """A transport without a password cannot authenticate."""
    client = make(session, emulator, None)
    with pytest.raises(InvalidAuthError):
        await client.async_call(GET_DEVICES)
    assert emulator.calls[-1][1] is False


async def test_headers_and_body_on_wire(session: aiohttp.ClientSession) -> None:
    """Verify headers, JSON body and Basic auth encoding."""
    seen: dict[str, Any] = {}

    async def handler(request: web.Request) -> web.Response:
        seen["headers"] = dict(request.headers)
        seen["body"] = await request.json()
        return web.json_response({"result": "OK", "output": {"k": "v"}})

    async with serve(handler) as server:
        client = JnapTransport(
            session, "127.0.0.1", server.port, use_ssl=False, password="pw"
        )
        out = await client.async_call(GET_INFO, {"a": 1})
        assert out == {"k": "v"}
        assert seen["body"] == {"a": 1}
        assert seen["headers"]["X-JNAP-Action"] == GET_INFO
        assert seen["headers"]["X-JNAP-Authorization"] == "Basic YWRtaW46cHc="
        assert seen["headers"]["Content-Type"].startswith("application/json")
        await client.async_call(GET_INFO, authenticated=False)
        assert "X-JNAP-Authorization" not in seen["headers"]
        assert seen["body"] == {}


# transaction framing --------------------------------------------------------


async def test_transaction_bare_list_body(session: aiohttp.ClientSession) -> None:
    """Transactions post a bare JSON list of {action, request}."""
    seen: dict[str, Any] = {}

    async def handler(request: web.Request) -> web.Response:
        seen["body"] = await request.json()
        seen["action"] = request.headers["X-JNAP-Action"]
        return web.json_response(
            {
                "result": "OK",
                "responses": [{"result": "OK", "output": {"n": i}} for i in range(2)],
            }
        )

    async with serve(handler) as server:
        client = JnapTransport(
            session, "127.0.0.1", server.port, use_ssl=False, password="pw"
        )
        res = await client.async_transaction(
            [JnapAction(WAN), JnapAction(GET_DEVICES, {"sinceRevision": 0})]
        )
    assert seen["action"] == ACTION_TRANSACTION
    assert seen["body"] == [
        {"action": WAN, "request": {}},
        {"action": GET_DEVICES, "request": {"sinceRevision": 0}},
    ]
    assert [r.output for r in res] == [{"n": 0}, {"n": 1}]


async def test_transaction_against_emulator(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """The emulator answers a transaction in order."""
    res = await make(session, emulator).async_transaction(
        [JnapAction(GET_DEVICES), JnapAction(WAN)]
    )
    assert all(r.ok for r in res)
    assert res[1].output["wanStatus"] == "Connected"


async def test_transaction_public_first_action_unauthenticates_rest(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """The hub authenticates a transaction by its first action (regression)."""
    res = await make(session, emulator).async_transaction(
        [JnapAction(WAN), JnapAction(GET_DEVICES)]
    )
    assert [r.result for r in res] == ["OK", "_ErrorUnauthorized"]


async def test_wrapped_body_rejected(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """A wrapped (dict) transaction body is rejected by the hub."""
    client = make(session, emulator)
    data = await client._post(
        ACTION_TRANSACTION,
        {"actions": [{"action": WAN, "request": {}}]},
        authenticated=True,
        read_only=True,
    )
    assert data == {"result": "_ErrorInvalidInput"}
    with pytest.raises(JnapResultError):
        tr._parse_transaction(data, 1)


async def test_transaction_responses_nested_under_output(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """A responses list nested under output is accepted."""
    raw(
        emulator,
        {
            "result": "OK",
            "output": {"responses": [{"result": "OK", "output": {"x": 1}}]},
        },
    )
    res = await make(session, emulator).async_transaction([JnapAction(WAN)])
    assert res == [JnapResponse("OK", {"x": 1})]


async def test_response_key_instead_of_result(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """A `response` key is accepted in place of `result`."""
    raw(emulator, {"response": "OK", "output": {"x": 1}})
    out = await make(session, emulator).async_call(WAN)
    assert out == {"x": 1}
    raw(
        emulator,
        {"response": "OK", "responses": [{"response": "OK", "output": {"y": 2}}]},
    )
    res = await make(session, emulator).async_transaction([JnapAction(WAN)])
    assert res[0].output == {"y": 2}


@pytest.mark.parametrize(
    "payload",
    [
        {"result": "OK"},
        {"result": "OK", "responses": []},
        {"result": "OK", "responses": "x"},
        {"result": "OK", "responses": [{"result": "OK"}, {"result": "OK"}]},
        {"result": "OK", "responses": ["x"]},
        {"result": "OK", "responses": [{"result": 5}]},
        {"result": "OK", "output": "x"},
        {"result": 5},
        {"nothing": 1},
        [{"result": "OK"}],
        "OK",
        None,
        5,
    ],
)
async def test_transaction_malformed(
    session: aiohttp.ClientSession, emulator: Emulator, payload: object
) -> None:
    """Malformed transaction payloads are UnsupportedDevice."""
    raw(emulator, payload)
    with pytest.raises(UnsupportedDeviceError):
        await make(session, emulator).async_transaction([JnapAction(WAN)])


async def test_transaction_non_ok_top_level_maps(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """A non-OK top-level transaction result maps via raise_for_result."""
    raw(emulator, {"result": "_ErrorUnauthorized", "responses": []})
    with pytest.raises(InvalidAuthError):
        await make(session, emulator).async_transaction([JnapAction(WAN)])


async def test_transaction_generic_top_level_error_keeps_responses(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """The hub's generic top-level Error does not hide per-action results."""
    raw(
        emulator,
        {
            "result": "Error",
            "responses": [
                {"result": "OK", "output": {"a": 1}},
                {"result": "_ErrorUnknownAction"},
            ],
        },
    )
    res = await make(session, emulator).async_transaction(
        [JnapAction(WAN), JnapAction(WAN)]
    )
    assert [r.result for r in res] == ["OK", "_ErrorUnknownAction"]


async def test_transaction_top_level_error_without_responses(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """A top-level Error with no responses raises the mapped error."""
    raw(emulator, {"result": "Error"})
    with pytest.raises(JnapResultError):
        await make(session, emulator).async_transaction([JnapAction(WAN)])


@pytest.mark.parametrize("payload", [[1], "x", 5, None, {"output": {}}, {"result": 1}])
async def test_call_malformed(
    session: aiohttp.ClientSession, emulator: Emulator, payload: object
) -> None:
    """Non-dict JSON or a missing result is UnsupportedDevice."""
    raw(emulator, payload)
    with pytest.raises(UnsupportedDeviceError):
        await make(session, emulator).async_call(WAN)


async def test_call_non_dict_output_becomes_empty(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """A non-dict output is treated as empty."""
    raw(emulator, {"result": "OK", "output": [1, 2]})
    assert await make(session, emulator).async_call(WAN) == {}


# HTTP-level failures --------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "exc"),
    [
        (401, InvalidAuthError),
        (403, InvalidAuthError),
        (404, UnsupportedDeviceError),
        (500, UnsupportedDeviceError),
        (204, UnsupportedDeviceError),
    ],
)
async def test_http_status(
    session: aiohttp.ClientSession,
    emulator: Emulator,
    status: int,
    exc: type[Exception],
) -> None:
    """HTTP statuses map to domain errors."""
    emulator.status_override = status
    with pytest.raises(exc):
        await make(session, emulator).async_call(WAN)


async def test_unsupported_error_names_the_http_status(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """The error carries the HTTP status so the cause can be logged."""
    emulator.status_override = 404
    with pytest.raises(UnsupportedDeviceError, match="HTTP 404"):
        await make(session, emulator).async_call(WAN)


@pytest.mark.security
async def test_unexpected_answer_names_no_address_or_server(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """Status and type only: no peer address and no Server header text."""
    emulator.status_override = 502
    emulator.fail_next = []
    with pytest.raises(CannotConnectError) as info:
        await make(session, emulator).async_call(WAN)
    text = str(info.value)
    assert text.startswith("HTTP 502 (")
    assert "127.0.0.1" not in text
    assert "Server" not in text
    assert "aiohttp" not in text


@pytest.mark.security
async def test_hostile_content_type_is_not_echoed(
    session: aiohttp.ClientSession,
) -> None:
    """A device-chosen Content-Type that is not a plain media type is dropped."""

    async def handler(request: web.Request) -> web.Response:
        return web.Response(
            status=404, body=b"x", headers={"Content-Type": "text/a b;c=192.0.2.10"}
        )

    async with serve(handler) as server:
        client = JnapTransport(
            session, "127.0.0.1", server.port, use_ssl=False, password="x"
        )
        with pytest.raises(UnsupportedDeviceError) as info:
            await client.async_call(WAN)
    assert str(info.value) == "HTTP 404 (unknown)"


@pytest.mark.security
async def test_redirect_to_another_scheme_names_no_target(
    session: aiohttp.ClientSession,
) -> None:
    """A redirect to an unusual scheme is reported without the scheme."""

    async def handler(request: web.Request) -> web.Response:
        return web.Response(status=302, headers={"Location": "ftp://192.0.2.10/x"})

    async with serve(handler) as server:
        client = JnapTransport(
            session, "127.0.0.1", server.port, use_ssl=False, password="x"
        )
        with pytest.raises(UnsupportedDeviceError) as info:
            await client.async_call(WAN)
    assert str(info.value).endswith("redirects to another scheme")
    assert "192.0.2.10" not in str(info.value)


@pytest.mark.security
@pytest.mark.parametrize(
    "result",
    [
        "Error at 192.0.2.10",
        "x" * 65,
        "",
        "Error\nInjected",
        "Fehler-ö",
    ],
)
async def test_result_code_outside_the_allow_list_is_unsupported(
    session: aiohttp.ClientSession, emulator: Emulator, result: str
) -> None:
    """Device text that is not a JNAP code never becomes an error message."""
    raw(emulator, {"result": result})
    with pytest.raises(UnsupportedDeviceError) as info:
        await make(session, emulator).async_call(WAN)
    assert not isinstance(info.value, JnapResultError)
    assert result not in str(info.value) or not result
    raw(emulator, {"result": "Error", "responses": [{"result": result}]})
    with pytest.raises(UnsupportedDeviceError):
        await make(session, emulator).async_transaction([JnapAction(WAN)])


@pytest.mark.parametrize("status", [502, 503, 504])
async def test_gateway_status_is_a_connection_error(
    session: aiohttp.ClientSession, emulator: Emulator, status: int
) -> None:
    """A proxy's 502/503/504 means the router is out of reach, not unsupported."""
    emulator.status_override = status
    with pytest.raises(CannotConnectError, match=f"HTTP {status}"):
        await make(session, emulator).async_call(WAN)


# one repeat of a read ---------------------------------------------------------


@pytest.mark.parametrize("outcome", ["502", "503", "504", "drop"])
async def test_read_is_repeated_once_after_a_transient_failure(
    session: aiohttp.ClientSession, emulator: Emulator, outcome: str
) -> None:
    """A gateway error or dropped connection on a read succeeds on the repeat."""
    emulator.fail_next = [outcome]
    out = await make(session, emulator).async_call(GET_INFO, authenticated=False)
    assert out["serialNumber"]
    assert emulator.fail_next == []


async def test_read_transaction_is_repeated_once(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """A transaction made only of reads is repeated too."""
    emulator.fail_next = ["502"]
    res = await make(session, emulator).async_transaction([JnapAction(GET_DEVICES)])
    assert res[0].ok


async def test_read_is_repeated_only_once(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """A second failure is reported, and no third request is sent."""
    emulator.fail_next = ["502", "502", "502"]
    with pytest.raises(CannotConnectError, match="HTTP 502"):
        await make(session, emulator).async_call(GET_INFO, authenticated=False)
    assert emulator.fail_next == ["502"]


@pytest.mark.parametrize("outcome", ["502", "drop"])
async def test_write_is_never_repeated(
    session: aiohttp.ClientSession, emulator: Emulator, outcome: str
) -> None:
    """A reboot or other write is sent once: it may have been applied."""
    emulator.fail_next = [outcome, "502"]
    with pytest.raises(CannotConnectError):
        await make(session, emulator).async_call(f"{JNAP_BASE}core/Reboot")
    assert emulator.fail_next == ["502"]


async def test_transaction_with_a_write_is_never_repeated(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """One write among reads makes the whole transaction single-shot."""
    emulator.fail_next = ["502", "502"]
    with pytest.raises(CannotConnectError):
        await make(session, emulator).async_transaction(
            [JnapAction(GET_DEVICES), JnapAction(f"{JNAP_BASE}core/Reboot")]
        )
    assert emulator.fail_next == ["502"]


async def test_rejected_credentials_are_not_repeated(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """An authentication answer is final: one attempt per refresh (REQ-SEC-06)."""
    emulator.fail_next = ["401", "502"]
    with pytest.raises(InvalidAuthError):
        await make(session, emulator).async_call(GET_INFO)
    assert emulator.fail_next == ["502"]


async def test_refused_connection_and_timeout_are_not_repeated(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """Only a failure the proxy or a stale connection causes is worth a repeat."""
    async with serve(_ok_handler) as server:
        port = server.port
    closed = JnapTransport(session, "127.0.0.1", port, use_ssl=False, password="x")
    with (
        patch.object(session, "post", wraps=session.post) as post,
        pytest.raises(CannotConnectError),
    ):
        await closed.async_call(WAN)
    assert post.call_count == 1
    emulator.delay = 1.0
    with (
        patch.object(tr, "TOTAL_TIMEOUT", 0.1),
        patch.object(session, "post", wraps=session.post) as post,
        pytest.raises(ConnectionTimeoutError, match="no answer"),
    ):
        await make(session, emulator).async_call(WAN)
    assert post.call_count == 1


# the cause is named -----------------------------------------------------------


async def test_dropped_connection_reason(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """A connection closed without an answer says so."""
    emulator.fail_next = ["drop", "drop"]
    with pytest.raises(CannotConnectError, match="server closed the connection"):
        await make(session, emulator).async_call(GET_INFO, authenticated=False)


@pytest.mark.security
async def test_refused_connection_reason(session: aiohttp.ClientSession) -> None:
    """A refused connection names the errno, never the address or port.

    The operating-system text reads "Connect call failed ('127.0.0.1', port)".
    """
    async with serve(_ok_handler) as server:
        port = server.port
    client = JnapTransport(session, "127.0.0.1", port, use_ssl=False, password="x")
    with pytest.raises(CannotConnectError) as info:
        await client.async_call(WAN)
    assert str(info.value) == "ECONNREFUSED"
    assert "127.0.0.1" not in str(info.value)
    assert str(port) not in str(info.value)


@pytest.mark.security
async def test_tls_failure_reason(session: aiohttp.ClientSession) -> None:
    """A failed TLS handshake names the error class, not its text."""
    error = aiohttp.ClientConnectorSSLError(
        MagicMock(), ssl.SSLError(1, "handshake with 192.0.2.10")
    )
    client = JnapTransport(session, "router.invalid", 443, use_ssl=True, password="x")
    with (
        patch.object(session, "post", side_effect=error),
        pytest.raises(CannotConnectError, match=r"^TLS error: SSLError$"),
    ):
        await client.async_call(WAN)


@pytest.mark.security
@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (OSError(errno.EHOSTUNREACH, "No route to 192.0.2.10:443"), "EHOSTUNREACH"),
        (OSError(0, "('192.0.2.10', 443)"), "OSError"),
        (OSError("('192.0.2.10', 443)"), "OSError"),
        (socket.gaierror(-2, "router.example.invalid"), "name resolution failed"),
        (ssl.SSLError(1, "192.0.2.10"), "SSLError"),
        (ValueError("192.0.2.10"), "ValueError"),
    ],
)
def test_os_error_name_never_carries_os_text(
    error: BaseException, expected: str
) -> None:
    """Only the symbolic errno or the class name is used."""
    assert tr.os_error_name(error) == expected


async def test_reason_without_an_os_message(session: aiohttp.ClientSession) -> None:
    """An error with no operating-system text falls back to its class name."""
    client = JnapTransport(session, "router.invalid", 443, use_ssl=True, password="x")
    with (
        patch.object(session, "post", side_effect=aiohttp.ClientPayloadError()),
        pytest.raises(CannotConnectError, match="ClientPayloadError"),
    ):
        await client.async_call(WAN)


async def test_invalid_json(session: aiohttp.ClientSession, emulator: Emulator) -> None:
    """Invalid JSON is UnsupportedDevice."""
    emulator.raw_override = b"<html>not json</html>"
    with pytest.raises(UnsupportedDeviceError, match="not JSON"):
        await make(session, emulator).async_call(WAN)


async def test_oversized_body(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """Bodies over 2 MiB are rejected."""
    emulator.raw_override = (
        b'{"result":"OK","output":{"p":"' + b"a" * (tr.MAX_BODY_BYTES + 10) + b'"}}'
    )
    with pytest.raises(UnsupportedDeviceError):
        await make(session, emulator).async_call(WAN)


async def test_body_just_under_limit_ok(
    session: aiohttp.ClientSession, emulator: Emulator
) -> None:
    """A large body below the limit is accepted."""
    pad = "a" * (tr.MAX_BODY_BYTES - 100)
    emulator.raw_override = json.dumps({"result": "OK", "output": {"p": pad}}).encode()
    out = await make(session, emulator).async_call(WAN)
    assert len(out["p"]) == len(pad)


async def test_timeout(session: aiohttp.ClientSession, emulator: Emulator) -> None:
    """A slow hub raises ConnectionTimeoutError (a CannotConnectError)."""
    emulator.delay = 1.0
    with (
        patch.object(tr, "TOTAL_TIMEOUT", 0.1),
        pytest.raises(ConnectionTimeoutError) as info,
    ):
        await make(session, emulator).async_call(WAN)
    assert isinstance(info.value, CannotConnectError)


async def test_connection_refused(session: aiohttp.ClientSession) -> None:
    """A closed port raises CannotConnectError."""
    async with serve(_ok_handler) as server:
        port = server.port
    client = JnapTransport(session, "127.0.0.1", port, use_ssl=False, password="x")
    with pytest.raises(CannotConnectError) as info:
        await client.async_call(WAN)
    assert not isinstance(info.value, ConnectionTimeoutError)


async def test_unresolvable_host(session: aiohttp.ClientSession) -> None:
    """A name that fails DNS raises HostNotFoundError (a CannotConnectError)."""
    dns_error = aiohttp.ClientConnectorDNSError(MagicMock(), OSError("dns"))
    client = JnapTransport(
        session, "no-such-host.invalid", 443, use_ssl=True, password="x"
    )
    with (
        patch.object(session, "post", side_effect=dns_error),
        pytest.raises(HostNotFoundError) as info,
    ):
        await client.async_call(WAN)
    assert isinstance(info.value, CannotConnectError)


async def test_no_redirects_followed(session: aiohttp.ClientSession) -> None:
    """Redirects are not followed and count as unsupported."""
    hits: list[str] = []

    async def target(request: web.Request) -> web.Response:
        hits.append("target")
        return web.json_response({"result": "OK"})

    async def redirect(request: web.Request) -> web.Response:
        raise web.HTTPFound("/elsewhere")

    app = web.Application()
    app.router.add_post("/JNAP/", redirect)
    app.router.add_post("/elsewhere", target)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    try:
        client = JnapTransport(
            session, "127.0.0.1", server.port, use_ssl=False, password="x"
        )
        with pytest.raises(
            UnsupportedDeviceError, match="another path on the same host"
        ):
            await client.async_call(WAN)
        assert hits == []
    finally:
        await server.close()


@pytest.mark.security
async def test_absolute_redirect_names_its_target(
    session: aiohttp.ClientSession,
) -> None:
    """An https redirect from a proxy names its scheme only, not host or path."""

    async def redirect(request: web.Request) -> web.Response:
        raise web.HTTPMovedPermanently("https://router.example/secret/path?x=1")

    app = web.Application()
    app.router.add_post("/JNAP/", redirect)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    try:
        client = JnapTransport(
            session, "127.0.0.1", server.port, use_ssl=False, password="x"
        )
        with pytest.raises(
            UnsupportedDeviceError, match=r"redirects to an https address$"
        ) as info:
            await client.async_call(WAN)
        assert "router.example" not in str(info.value)
    finally:
        await server.close()


# misc -----------------------------------------------------------------------


def test_repr_hides_password(session: aiohttp.ClientSession) -> None:
    """The repr and str never contain the password or its encoding."""
    secret = "example-password"  # noqa: S105
    client = JnapTransport(MagicMock(), "192.0.2.1", 80, use_ssl=True, password=secret)
    text = repr(client) + str(client)
    assert secret not in text
    assert "YWRtaW4" not in text
    assert "ssl=True" in text


@pytest.mark.parametrize(
    ("host", "use_ssl", "expected"),
    [
        ("192.0.2.1", False, "http://192.0.2.1:80/JNAP/"),
        ("192.0.2.1", True, "https://192.0.2.1:80/JNAP/"),
        ("2001:db8::1", False, "http://[2001:db8::1]:80/JNAP/"),
        ("router.example", False, "http://router.example:80/JNAP/"),
    ],
)
def test_url(host: str, use_ssl: bool, expected: str) -> None:
    """_url builds scheme/bracketing for the configured host only."""
    client = JnapTransport(MagicMock(), host, 80, use_ssl=use_ssl, password=None)
    assert client._url() == expected


# helpers --------------------------------------------------------------------


async def _ok_handler(request: web.Request) -> web.Response:
    return web.json_response({"result": "OK"})


class _Serve:
    def __init__(self, handler: Callable[[web.Request], Awaitable[web.Response]]):
        app = web.Application()
        app.router.add_post("/JNAP/", handler)
        self._server = TestServer(app, host="127.0.0.1")

    async def __aenter__(self) -> TestServer:
        await self._server.start_server()
        return self._server

    async def __aexit__(self, *exc: object) -> None:
        await self._server.close()


def serve(handler: Callable[[web.Request], Awaitable[web.Response]]) -> _Serve:
    """Serve one handler at /JNAP/ on loopback."""
    return _Serve(handler)

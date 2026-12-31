"""Certificate pinning (trust on first use) and encrypted host and port."""

from __future__ import annotations

import json
import socket
import ssl
from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ha_linksys_routers.application import credentials
from custom_components.ha_linksys_routers.application.credentials import (
    async_decrypt_connection,
    async_encrypt_connection,
    async_rotate_key,
)
from custom_components.ha_linksys_routers.const import (
    CONF_PIN_CERTIFICATE,
    CONF_PINNED_FINGERPRINT,
    CONF_USE_SSL,
    CONFIG_ENTRY_MINOR_VERSION,
    DOMAIN,
    ISSUE_CERT_VERIFICATION_DISABLED,
    ISSUE_CERTIFICATE_CHANGED,
)
from custom_components.ha_linksys_routers.diagnostics import TO_REDACT
from custom_components.ha_linksys_routers.domain.errors import (
    CannotConnectError,
    CertificateMismatchError,
    ConnectionTimeoutError,
    HostNotFoundError,
    SecretUnavailableError,
)
from custom_components.ha_linksys_routers.domain.models import ConnectionSettings
from custom_components.ha_linksys_routers.infrastructure import tls
from custom_components.ha_linksys_routers.infrastructure.transport import JnapTransport
from tests.emulator.server import PASSWORD, PRIMARY_SERIAL, Emulator

pytestmark = pytest.mark.security

WRONG_PIN = "0" * 64
ACTION = "http://linksys.com/jnap/core/GetDeviceInfo"
AUDIT = "custom_components.ha_linksys_routers.audit"


@pytest.fixture
async def tls_emulator() -> AsyncGenerator[Emulator]:
    """Yield an emulator that speaks HTTPS with a self-signed certificate."""
    emu = Emulator()
    await emu.start(use_ssl=True)
    yield emu
    await emu.stop()


@pytest.fixture(autouse=True)
def quiet_loop(hass: HomeAssistant) -> None:
    """Silence the server log of a handshake that the client aborts on purpose."""
    hass.loop.set_exception_handler(lambda _loop, _ctx: None)


async def _pin(emu: Emulator) -> str:
    return await tls.async_fetch_fingerprint("127.0.0.1", emu.port, tls.probe_context())


async def _entry(
    hass: HomeAssistant, emu: Emulator, *, fingerprint: str | None
) -> MockConfigEntry:
    data = await async_encrypt_connection(
        hass,
        ConnectionSettings(
            host="127.0.0.1",
            port=emu.port,
            use_ssl=True,
            verify_ssl=False,
            password=PASSWORD,
            fingerprint=fingerprint,
        ),
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=data,
        minor_version=CONFIG_ENTRY_MINOR_VERSION,
        unique_id=PRIMARY_SERIAL,
        title="Linksys MX2000 5678",
    )
    entry.add_to_hass(hass)
    return entry


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _issue_ids(hass: HomeAssistant) -> set[str]:
    return {i for (_, i) in ir.async_get(hass).issues}


# --- tls.py ------------------------------------------------------------------


async def test_fetch_returns_the_sha256_of_the_served_certificate(
    tls_emulator: Emulator,
) -> None:
    """The fingerprint is the SHA-256 of the certificate the router serves."""
    first = await _pin(tls_emulator)
    assert len(first) == 64
    assert first == await _pin(tls_emulator)  # stable for one certificate
    assert first == first.lower()


def test_fingerprint_of_is_sha256_hex() -> None:
    """A fingerprint is a SHA-256 digest in hexadecimal."""
    assert tls.fingerprint_of(b"abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


async def test_fetch_from_a_plain_http_port_fails_closed(emulator: Emulator) -> None:
    """A port without TLS gives an error and no fingerprint."""
    with pytest.raises(CannotConnectError):
        await tls.async_fetch_fingerprint(
            "127.0.0.1", emulator.port, tls.probe_context()
        )


async def test_fetch_from_a_closed_port_fails() -> None:
    """A closed port gives an error and no fingerprint."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with pytest.raises(CannotConnectError):
        await tls.async_fetch_fingerprint("127.0.0.1", port, tls.probe_context())


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (socket.gaierror(-2, "Name or service not known"), HostNotFoundError),
        (TimeoutError(), ConnectionTimeoutError),
        (ssl.SSLError("handshake"), CannotConnectError),
    ],
)
async def test_fetch_maps_connection_errors(
    raised: Exception, expected: type[Exception]
) -> None:
    """Connection failures become domain errors."""
    with (
        patch.object(tls.asyncio, "open_connection", AsyncMock(side_effect=raised)),
        pytest.raises(expected),
    ):
        await tls.async_fetch_fingerprint("router.invalid", 443, tls.probe_context())


async def test_fetch_without_a_peer_certificate_fails() -> None:
    """A connection without a certificate is refused and closed."""
    writer = MagicMock()
    writer.get_extra_info.return_value = None
    with (
        patch.object(
            tls.asyncio, "open_connection", AsyncMock(return_value=(None, writer))
        ),
        pytest.raises(CannotConnectError),
    ):
        await tls.async_fetch_fingerprint("127.0.0.1", 443, tls.probe_context())
    writer.transport.abort.assert_called_once()


# --- transport ---------------------------------------------------------------


async def test_transport_accepts_the_pinned_certificate(tls_emulator: Emulator) -> None:
    """A request succeeds when the certificate matches the pin."""
    pin = await _pin(tls_emulator)
    connector = aiohttp.TCPConnector(ssl=False)
    async with aiohttp.ClientSession(connector=connector) as session:
        transport = JnapTransport(
            session,
            "127.0.0.1",
            tls_emulator.port,
            use_ssl=True,
            password=PASSWORD,
            fingerprint=pin,
        )
        assert await transport.async_call(ACTION)


async def test_transport_refuses_any_other_certificate_without_leaking(
    tls_emulator: Emulator,
) -> None:
    """Another certificate is refused without leaking connection details."""
    connector = aiohttp.TCPConnector(ssl=False)
    async with aiohttp.ClientSession(connector=connector) as session:
        transport = JnapTransport(
            session,
            "127.0.0.1",
            tls_emulator.port,
            use_ssl=True,
            password=PASSWORD,
            fingerprint=WRONG_PIN,
        )
        with pytest.raises(CertificateMismatchError) as caught:
            await transport.async_call(ACTION)
    text = f"{caught.value!s} {caught.value!r}"
    assert WRONG_PIN not in text
    assert "127.0.0.1" not in text
    # Raised from None: no chained aiohttp error carries either fingerprint.
    assert caught.value.__cause__ is None
    assert caught.value.__suppress_context__ is True
    # The mismatch happens in the handshake: no request reached the router.
    assert tls_emulator.calls == []


async def test_mismatch_is_not_retried(tls_emulator: Emulator) -> None:
    """A certificate mismatch is final and is not retried."""
    connector = aiohttp.TCPConnector(ssl=False)
    async with aiohttp.ClientSession(connector=connector) as session:
        transport = JnapTransport(
            session,
            "127.0.0.1",
            tls_emulator.port,
            use_ssl=True,
            password=PASSWORD,
            fingerprint=WRONG_PIN,
        )
        with (
            patch.object(session, "post", wraps=session.post) as post,
            pytest.raises(CertificateMismatchError),
        ):
            await transport.async_call(ACTION)
    assert post.call_count == 1


# --- config flow -------------------------------------------------------------


async def _user(hass: HomeAssistant, emu: Emulator, **over: Any) -> Any:
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    data = {
        CONF_HOST: "127.0.0.1",
        CONF_PORT: emu.port,
        CONF_PASSWORD: PASSWORD,
        CONF_USE_SSL: True,
        CONF_VERIFY_SSL: False,
    }
    data.update(over)
    return await hass.config_entries.flow.async_configure(form["flow_id"], data)


async def test_form_offers_pinning_on_by_default(hass: HomeAssistant) -> None:
    """The setup form has pinning turned on."""
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    for key in form["data_schema"].schema:
        if key == CONF_PIN_CERTIFICATE:
            assert key.default() is True
            return
    raise AssertionError("pin_certificate missing")


async def test_setup_pins_the_certificate_and_stores_everything_encrypted(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """Setup stores the pin and encrypts the connection details."""
    result = await _user(hass, tls_emulator)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = result["data"]
    assert data[CONF_PINNED_FINGERPRINT] == await _pin(tls_emulator)
    assert CONF_PIN_CERTIFICATE not in data
    for key in (CONF_HOST, CONF_PORT, CONF_PASSWORD):
        assert data[key].startswith("enc:v1:")
    text = json.dumps(data)
    assert "127.0.0.1" not in text
    assert PASSWORD not in text
    # Pinned, so the "certificate is not verified" warning does not apply.
    assert f"{ISSUE_CERT_VERIFICATION_DISABLED}_{result['result'].entry_id}" not in (
        _issue_ids(hass)
    )


async def test_setup_without_pinning_keeps_the_warning(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """Without a pin the unverified connection still has its warning."""
    result = await _user(hass, tls_emulator, **{CONF_PIN_CERTIFICATE: False})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PINNED_FINGERPRINT] is None
    assert f"{ISSUE_CERT_VERIFICATION_DISABLED}_{result['result'].entry_id}" in (
        _issue_ids(hass)
    )


async def test_setup_with_plain_http_stores_no_pin(
    hass: HomeAssistant, emulator: Emulator
) -> None:
    """Plain HTTP has no certificate to pin."""
    result = await _user(hass, emulator, **{CONF_USE_SSL: False})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PINNED_FINGERPRINT] is None


async def test_setup_pin_failure_is_reported_not_stored(
    hass: HomeAssistant, emulator: Emulator
) -> None:
    """HTTPS against a plain HTTP port fails before any password is sent."""
    result = await _user(hass, emulator)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert emulator.calls == []


async def test_setup_uses_the_pin_for_the_probe(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """A certificate that changes between the fetch and the probe is refused."""
    with patch(
        "custom_components.ha_linksys_routers.config_flow.async_pin_certificate",
        AsyncMock(return_value=WRONG_PIN),
    ):
        result = await _user(hass, tls_emulator)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "certificate_changed"}
    assert tls_emulator.calls == []
    assert hass.config_entries.async_entries(DOMAIN) == []


async def test_verification_replaces_the_pin(
    hass: HomeAssistant, emulator: Emulator
) -> None:
    """With certificate verification on, no pin is taken."""
    with patch(
        "custom_components.ha_linksys_routers.config_flow.async_pin_certificate",
        AsyncMock(),
    ) as pin:
        result = await _user(
            hass, emulator, **{CONF_USE_SSL: False, CONF_VERIFY_SSL: True}
        )
    pin.assert_not_awaited()
    assert result["data"][CONF_PINNED_FINGERPRINT] is None


async def test_reauth_keeps_the_pin_and_refuses_a_changed_certificate(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """Reauthentication never accepts a new certificate."""
    entry = await _entry(hass, tls_emulator, fingerprint=WRONG_PIN)
    form = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "certificate_changed"}
    assert tls_emulator.calls == []
    stored = await async_decrypt_connection(hass, entry.data)
    assert stored.fingerprint == WRONG_PIN  # reauth never re-trusts


async def test_reauth_with_the_pinned_certificate_succeeds(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """Reauthentication works while the pinned certificate is served."""
    pin = await _pin(tls_emulator)
    entry = await _entry(hass, tls_emulator, fingerprint=pin)
    form = await entry.start_reauth_flow(hass)
    with patch(
        "custom_components.ha_linksys_routers.async_setup_entry", return_value=True
    ):
        result = await hass.config_entries.flow.async_configure(
            form["flow_id"], {CONF_PASSWORD: PASSWORD}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    stored = await async_decrypt_connection(hass, entry.data)
    assert stored.fingerprint == pin
    assert stored.host == "127.0.0.1"


async def test_reauth_without_the_key_asks_to_reconfigure(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """Unreadable connection details send the user to Reconfigure."""
    entry = await _entry(hass, tls_emulator, fingerprint=None)
    hass.config_entries.async_update_entry(
        entry,
        data={**entry.data, CONF_HOST: "enc:v1:not-a-valid-token"},
    )
    form = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_needs_reconfigure"


async def _reconfigure(hass: HomeAssistant, entry: Any, port: int, **over: Any) -> Any:
    form = await entry.start_reconfigure_flow(hass)
    assert form["step_id"] == "reconfigure"
    with patch(
        "custom_components.ha_linksys_routers.async_setup_entry", return_value=True
    ):
        result = await hass.config_entries.flow.async_configure(
            form["flow_id"],
            {
                CONF_HOST: "127.0.0.1",
                CONF_PORT: port,
                CONF_USE_SSL: True,
                CONF_VERIFY_SSL: False,
                CONF_PIN_CERTIFICATE: True,
                **over,
            },
        )
        await hass.async_block_till_done()
    return result


async def test_reconfigure_pins_the_certificate_now_presented(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """Reconfigure replaces the pin with the current certificate."""
    entry = await _entry(hass, tls_emulator, fingerprint=WRONG_PIN)
    result = await _reconfigure(
        hass, entry, tls_emulator.port, **{CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    stored = await async_decrypt_connection(hass, entry.data)
    assert stored.fingerprint == await _pin(tls_emulator)


@pytest.mark.security
@pytest.mark.parametrize("pin", [True, False])
async def test_reconfigure_never_sends_the_stored_password_to_a_new_certificate(
    hass: HomeAssistant, tls_emulator: Emulator, pin: bool
) -> None:
    """A changed certificate needs the password to be entered again."""
    entry = await _entry(hass, tls_emulator, fingerprint=WRONG_PIN)
    result = await _reconfigure(
        hass, entry, tls_emulator.port, **{CONF_PIN_CERTIFICATE: pin}
    )
    assert result["errors"] == {"base": "password_required"}
    assert not tls_emulator.calls
    stored = await async_decrypt_connection(hass, entry.data)
    assert stored.fingerprint == WRONG_PIN


@pytest.mark.security
async def test_reconfigure_needs_the_password_to_stop_verifying(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """Turning verification off needs the password again."""
    entry = await _entry(hass, tls_emulator, fingerprint=None)
    data = {**entry.data, CONF_VERIFY_SSL: True}
    hass.config_entries.async_update_entry(entry, data=data)
    result = await _reconfigure(hass, entry, tls_emulator.port)
    assert result["errors"] == {"base": "password_required"}
    assert not tls_emulator.calls


async def test_reconfigure_with_the_same_certificate_keeps_the_password(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """An unchanged certificate keeps the stored password usable."""
    pin = await _pin(tls_emulator)
    entry = await _entry(hass, tls_emulator, fingerprint=pin)
    result = await _reconfigure(hass, entry, tls_emulator.port)
    assert result["reason"] == "reconfigure_successful"
    stored = await async_decrypt_connection(hass, entry.data)
    assert (stored.fingerprint, stored.password) == (pin, PASSWORD)


async def test_reconfigure_can_turn_pinning_off(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """Pinning can be turned off in Reconfigure."""
    entry = await _entry(hass, tls_emulator, fingerprint=await _pin(tls_emulator))
    await _reconfigure(
        hass,
        entry,
        tls_emulator.port,
        **{CONF_PASSWORD: PASSWORD, CONF_PIN_CERTIFICATE: False},
    )
    assert (await async_decrypt_connection(hass, entry.data)).fingerprint is None


# --- setup and runtime -------------------------------------------------------


async def test_setup_with_the_pinned_certificate_loads(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """The entry loads while the pinned certificate is served."""
    entry = await _entry(hass, tls_emulator, fingerprint=await _pin(tls_emulator))
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert f"{ISSUE_CERTIFICATE_CHANGED}_{entry.entry_id}" not in _issue_ids(hass)
    assert f"{ISSUE_CERT_VERIFICATION_DISABLED}_{entry.entry_id}" not in _issue_ids(
        hass
    )


async def test_setup_with_a_changed_certificate_fails_closed(
    hass: HomeAssistant, tls_emulator: Emulator, caplog: pytest.LogCaptureFixture
) -> None:
    """The entry does not load when the certificate changed."""
    caplog.set_level("INFO", logger=AUDIT)
    entry = await _entry(hass, tls_emulator, fingerprint=WRONG_PIN)
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert f"{ISSUE_CERTIFICATE_CHANGED}_{entry.entry_id}" in _issue_ids(hass)
    assert tls_emulator.calls == []  # the password never left Home Assistant
    assert "event=certificate outcome=mismatch" in caplog.text
    assert WRONG_PIN not in caplog.text
    assert "127.0.0.1" not in caplog.text
    # No reauth is offered: a new password cannot fix a changed certificate.
    assert not any(
        f["context"]["source"] == "reauth"
        for f in hass.config_entries.flow.async_progress()
    )


async def test_runtime_mismatch_raises_the_issue_and_recovery_clears_it(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """The repair issue follows a certificate mismatch at runtime."""
    entry = await _entry(hass, tls_emulator, fingerprint=await _pin(tls_emulator))
    await _setup(hass, entry)
    coordinator = entry.runtime_data
    issue = f"{ISSUE_CERTIFICATE_CHANGED}_{entry.entry_id}"
    with patch(
        "custom_components.ha_linksys_routers.infrastructure.linksys_client."
        "LinksysClient.async_fetch_fast",
        AsyncMock(side_effect=CertificateMismatchError("changed")),
    ):
        await coordinator.async_refresh()
    assert coordinator.last_update_success is False
    assert issue in _issue_ids(hass)
    await coordinator.async_refresh()
    assert coordinator.last_update_success is True
    assert issue not in _issue_ids(hass)


# --- encrypted host and port -------------------------------------------------


async def test_connection_round_trip_and_missing_values(hass: HomeAssistant) -> None:
    """Encrypted settings decrypt unchanged, and a missing value is an error."""
    settings = ConnectionSettings(
        host="router.example",
        port=8443,
        use_ssl=True,
        verify_ssl=False,
        password="pw",
        fingerprint="ab" * 32,
    )
    data = await async_encrypt_connection(hass, settings)
    assert await async_decrypt_connection(hass, data) == settings
    assert "password" not in repr(settings)
    for key in (CONF_HOST, CONF_PORT, CONF_PASSWORD):
        broken = {k: v for k, v in data.items() if k != key}
        with pytest.raises(SecretUnavailableError):
            await async_decrypt_connection(hass, broken)


async def test_plaintext_host_is_not_accepted_after_migration(
    hass: HomeAssistant,
) -> None:
    """A plaintext host or port in the entry is refused."""
    data = await async_encrypt_connection(
        hass,
        ConnectionSettings("h", 443, True, False, "pw"),
    )
    with pytest.raises(SecretUnavailableError):
        await async_decrypt_connection(hass, {**data, CONF_HOST: "h"})
    with pytest.raises(SecretUnavailableError):
        await async_decrypt_connection(hass, {**data, CONF_PORT: "not-a-number"})


async def test_key_rotation_re_encrypts_host_and_port(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """Key rotation covers the host and port as well."""
    entry = await _entry(hass, tls_emulator, fingerprint=None)
    before = dict(entry.data)
    await async_rotate_key(hass)
    for key in (CONF_HOST, CONF_PORT, CONF_PASSWORD):
        assert entry.data[key] != before[key]
        assert entry.data[key].startswith("enc:v1:")
    stored = await async_decrypt_connection(hass, entry.data)
    assert (stored.host, stored.port) == ("127.0.0.1", tls_emulator.port)
    assert stored.password == PASSWORD


def test_diagnostics_redact_the_address_port_and_pin() -> None:
    """Diagnostics never show the address, port or pin."""
    for key in (CONF_HOST, CONF_PORT, CONF_PASSWORD, CONF_PINNED_FINGERPRINT):
        assert key in TO_REDACT
    assert credentials.is_encrypted("enc:v1:x")


# --- malformed stored pin ------------------------------------------------------


@pytest.mark.security
@pytest.mark.parametrize("pin", ["zz" * 32, "ab" * 31, "ab" * 33, 12345, ["ab" * 32]])
async def test_malformed_stored_pin_fails_closed(hass: HomeAssistant, pin: Any) -> None:
    """A damaged pin is a secret problem, never a raw error or no pin at all."""
    data = await async_encrypt_connection(
        hass, ConnectionSettings("router.example", 443, True, False, "pw")
    )
    with pytest.raises(SecretUnavailableError):
        await async_decrypt_connection(hass, {**data, CONF_PINNED_FINGERPRINT: pin})


@pytest.mark.security
async def test_malformed_stored_pin_starts_reauthentication(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """Setup with a damaged pin follows the documented secret-unavailable flow."""
    entry = await _entry(hass, tls_emulator, fingerprint=None)
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_PINNED_FINGERPRINT: "not-hex"}
    )
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == ["reauth"]
    assert tls_emulator.calls == []


# --- probe context ---------------------------------------------------------------


def test_probe_context_is_built_once() -> None:
    """The unverified probe context is cached and needs TLS 1.2 at least."""
    first = tls.probe_context()
    assert first is tls.probe_context()
    assert first.verify_mode is ssl.CERT_NONE
    assert first.minimum_version is ssl.TLSVersion.TLSv1_2


async def test_pin_builds_the_context_off_the_event_loop(
    hass: HomeAssistant, tls_emulator: Emulator
) -> None:
    """The context is created in the executor, never on the event loop."""
    from custom_components.ha_linksys_routers.application.onboarding import (  # noqa: PLC0415
        async_pin_certificate,
    )

    with patch.object(
        hass, "async_add_executor_job", wraps=hass.async_add_executor_job
    ) as executor:
        pin = await async_pin_certificate(hass, "127.0.0.1", tls_emulator.port)
    executor.assert_called_once_with(tls.probe_context)
    assert pin == await _pin(tls_emulator)

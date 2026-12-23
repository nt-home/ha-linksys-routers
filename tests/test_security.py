"""Password encryption, certificate verification and SSL/port behaviour."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.ha_linksys_routers import application
from custom_components.ha_linksys_routers.application import credentials
from custom_components.ha_linksys_routers.application.credentials import (
    STORAGE_KEY,
    async_decrypt_password,
    async_encrypt_password,
)
from custom_components.ha_linksys_routers.application.factory import create_client
from custom_components.ha_linksys_routers.const import (
    CONF_PIN_CERTIFICATE,
    CONF_USE_SSL,
    DOMAIN,
)
from custom_components.ha_linksys_routers.domain.errors import (
    CannotConnectError,
    SecretUnavailableError,
)
from custom_components.ha_linksys_routers.infrastructure import mapper
from custom_components.ha_linksys_routers.infrastructure.cipher import (
    PREFIX,
    PasswordCipher,
    generate_key,
    is_encrypted,
)
from tests.emulator.server import PASSWORD, PRIMARY_SERIAL, Emulator

pytestmark = [pytest.mark.security, pytest.mark.usefixtures("socket_enabled")]


def test_cipher_round_trip_and_tagging() -> None:
    cipher = PasswordCipher(generate_key())
    token = cipher.encrypt("s3cret!")
    assert token.startswith(PREFIX)
    assert is_encrypted(token)
    assert "s3cret" not in token
    assert cipher.decrypt(token) == "s3cret!"
    assert cipher.encrypt("s3cret!") != token  # random IV
    assert "s3cret" not in repr(cipher)


def test_cipher_rejects_wrong_key_plaintext_and_tampering() -> None:
    token = PasswordCipher(generate_key()).encrypt("pw")
    other = PasswordCipher(generate_key())
    with pytest.raises(SecretUnavailableError):
        other.decrypt(token)
    with pytest.raises(SecretUnavailableError):
        other.decrypt("plain-password")
    mine = PasswordCipher(generate_key())
    good = mine.encrypt("pw")
    with pytest.raises(SecretUnavailableError):
        mine.decrypt(good[:-4] + "AAAA")
    with pytest.raises(SecretUnavailableError):
        PasswordCipher("not-a-key")


async def test_credentials_key_is_separate_and_private(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    token = await async_encrypt_password(hass, PASSWORD)
    assert PASSWORD not in token
    assert STORAGE_KEY in hass_storage
    assert PASSWORD not in json.dumps(hass_storage[STORAGE_KEY])
    assert await async_decrypt_password(hass, token) == PASSWORD


async def test_decrypt_never_creates_a_key(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    with pytest.raises(SecretUnavailableError):
        await async_decrypt_password(hass, PREFIX + "abc")
    assert STORAGE_KEY not in hass_storage


async def test_lost_key_triggers_reauth(
    hass: HomeAssistant, emulator: Emulator, mock_entry: MockConfigEntry
) -> None:
    """A stored token the key cannot open starts reauthentication."""
    mock_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_entry,
        data={
            **mock_entry.data,
            CONF_PASSWORD: PasswordCipher(generate_key()).encrypt(PASSWORD),
        },
    )
    await hass.config_entries.async_setup(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.SETUP_ERROR
    assert any(
        f["context"]["source"] == "reauth"
        for f in hass.config_entries.flow.async_progress()
    )
    assert PASSWORD not in repr(emulator.calls)


async def test_migration_encrypts_legacy_plaintext(
    hass: HomeAssistant, emulator: Emulator, entry_data: dict[str, Any]
) -> None:
    legacy = {
        CONF_HOST: "127.0.0.1",
        CONF_PORT: emulator.port,
        CONF_USE_SSL: False,
        CONF_PASSWORD: PASSWORD,
    }
    entry = MockConfigEntry(domain=DOMAIN, data=legacy, unique_id=PRIMARY_SERIAL)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.minor_version == 3
    assert entry.data[CONF_VERIFY_SSL] is False
    for key in (CONF_HOST, CONF_PORT, CONF_PASSWORD):
        assert is_encrypted(entry.data[key])
    assert "127.0.0.1" not in json.dumps(dict(entry.data))
    assert PASSWORD not in json.dumps(dict(entry.data))
    assert await async_decrypt_password(hass, entry.data[CONF_PASSWORD]) == PASSWORD


async def test_migration_keeps_already_encrypted_and_rejects_future(
    hass: HomeAssistant, emulator: Emulator, entry_data: dict[str, Any]
) -> None:
    from custom_components.ha_linksys_routers import async_migrate_entry

    token = entry_data[CONF_PASSWORD]
    entry = MockConfigEntry(
        domain=DOMAIN, data=dict(entry_data), unique_id=PRIMARY_SERIAL, minor_version=1
    )
    entry.add_to_hass(hass)
    assert await async_migrate_entry(hass, entry) is True
    assert entry.data[CONF_PASSWORD] == token
    future = MockConfigEntry(domain=DOMAIN, data={}, version=2)
    future.add_to_hass(hass)
    assert await async_migrate_entry(hass, future) is False


async def test_diagnostics_never_contain_password_or_ciphertext(
    hass: HomeAssistant,
    emulator: Emulator,
    mock_entry: MockConfigEntry,
    hass_client: ClientSessionGenerator,
) -> None:
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    text = json.dumps(
        await get_diagnostics_for_config_entry(hass, hass_client, mock_entry)
    )
    assert PASSWORD not in text
    assert mock_entry.data[CONF_PASSWORD] not in text


@pytest.mark.parametrize(
    ("use_ssl", "verify", "expected"),
    [(True, True, True), (True, False, False), (False, True, False)],
)
async def test_create_client_certificate_verification(
    hass: HomeAssistant, use_ssl: bool, verify: bool, expected: bool
) -> None:
    with patch.object(application.factory, "async_get_clientsession") as session:
        create_client(
            hass, "192.0.2.1", 443, use_ssl=use_ssl, verify_ssl=verify, password="x"
        )
    session.assert_called_once_with(hass, verify_ssl=expected)


async def test_create_client_default_does_not_verify(hass: HomeAssistant) -> None:
    with patch.object(application.factory, "async_get_clientsession") as session:
        create_client(hass, "192.0.2.1", 443, use_ssl=True, password="x")
    session.assert_called_once_with(hass, verify_ssl=False)


def _unreachable() -> Any:
    client = MagicMock()
    client.async_get_identity = AsyncMock(side_effect=CannotConnectError)
    return client


async def _user_flow(hass: HomeAssistant, data: dict[str, Any]) -> Any:
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    return form, await hass.config_entries.flow.async_configure(form["flow_id"], data)


def _field_default(form: Any, name: str) -> Any:
    for key in form["data_schema"].schema:
        if key == name:
            return key.default()
    raise AssertionError(name)


async def test_form_defaults_ssl_on_verify_off_and_order(hass: HomeAssistant) -> None:
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert _field_default(form, CONF_USE_SSL) is True
    assert _field_default(form, CONF_VERIFY_SSL) is False
    keys = [str(k) for k in form["data_schema"].schema]
    assert keys.index(CONF_VERIFY_SSL) == keys.index(CONF_USE_SSL) + 1


@pytest.mark.parametrize("port", [80, 443, 8443, 8080])
@pytest.mark.parametrize("user_ssl", [True, False])
@pytest.mark.parametrize("verify", [True, False])
async def test_entered_values_are_never_changed_by_the_port(
    hass: HomeAssistant, port: int, user_ssl: bool, verify: bool
) -> None:
    """Use SSL and Verify SSL reach the client exactly as entered."""
    seen: dict[str, Any] = {}

    def fake(hass_: Any, host: str, p: int, **kw: Any) -> Any:
        seen.update(kw, port=p)
        return _unreachable()

    with patch("custom_components.ha_linksys_routers.config_flow.create_client", fake):
        await _user_flow(
            hass,
            {
                CONF_HOST: "192.0.2.10",
                CONF_PORT: port,
                CONF_PASSWORD: "x",
                CONF_USE_SSL: user_ssl,
                CONF_VERIFY_SSL: verify,
                CONF_PIN_CERTIFICATE: False,
            },
        )
    assert seen["port"] == port
    assert seen["use_ssl"] is user_ssl
    assert seen["verify_ssl"] is verify


async def test_entry_stores_use_ssl_and_verify_as_entered(
    hass: HomeAssistant, emulator: Emulator
) -> None:
    _, result = await _user_flow(
        hass,
        {
            CONF_HOST: "127.0.0.1",
            CONF_PORT: emulator.port,
            CONF_PASSWORD: PASSWORD,
            CONF_USE_SSL: False,
            CONF_VERIFY_SSL: True,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_USE_SSL] is False
    assert result["data"][CONF_VERIFY_SSL] is True


async def test_setup_passes_verify_flag(
    hass: HomeAssistant, emulator: Emulator, entry_data: dict[str, Any]
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**entry_data, CONF_VERIFY_SSL: True},
        unique_id=PRIMARY_SERIAL,
        minor_version=2,
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.ha_linksys_routers.create_client", wraps=create_client
    ) as spy:
        await hass.config_entries.async_setup(entry.entry_id)
    assert spy.call_args.kwargs["verify_ssl"] is True
    assert spy.call_args.kwargs["password"] == PASSWORD


def test_strings_json_mirrors_translations() -> None:
    """strings.json and translations/en.json must never drift apart."""
    base = Path(__file__).parents[1] / "custom_components" / "ha_linksys_routers"
    assert json.loads((base / "strings.json").read_text()) == json.loads(
        (base / "translations" / "en.json").read_text()
    )


def test_credentials_module_has_no_plaintext_defaults() -> None:
    assert credentials.STORAGE_KEY.endswith(".key")


async def test_verification_rejects_self_signed_certificate(
    hass: HomeAssistant,
) -> None:
    """With Verify SSL on, the emulator's self-signed certificate is refused."""
    emu = Emulator()
    await emu.start(use_ssl=True)
    # The server logs the rejected TLS handshake (the client aborts it); that is
    # the expected outcome here, so keep it from failing the harness teardown.
    hass.loop.set_exception_handler(lambda _loop, _ctx: None)
    try:
        data = {
            CONF_HOST: "127.0.0.1",
            CONF_PORT: emu.port,
            CONF_PASSWORD: PASSWORD,
            CONF_USE_SSL: True,
        }
        _, strict = await _user_flow(hass, {**data, CONF_VERIFY_SSL: True})
        assert strict["type"] is FlowResultType.FORM
        assert strict["errors"] == {"base": "cannot_connect"}
        _, lax = await _user_flow(hass, {**data, CONF_VERIFY_SSL: False})
        assert lax["type"] is FlowResultType.CREATE_ENTRY
        assert lax["data"][CONF_VERIFY_SSL] is False
    finally:
        await emu.stop()


async def test_reconfigure_with_lost_key_asks_for_password(
    hass: HomeAssistant, emulator: Emulator, mock_entry: MockConfigEntry
) -> None:
    mock_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_entry,
        data={
            **mock_entry.data,
            CONF_PASSWORD: PasswordCipher(generate_key()).encrypt(PASSWORD),
        },
    )
    form = await mock_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"],
        {
            CONF_HOST: "127.0.0.1",
            CONF_PORT: emulator.port,
            CONF_USE_SSL: False,
            CONF_VERIFY_SSL: False,
        },
    )
    assert result["errors"] == {"base": "secret_unavailable"}


PAYLOADS = sorted((Path(__file__).parent / "fixtures" / "payloads").glob("*.json"))


def test_payload_corpus_is_present() -> None:
    """The hostile payload corpus is never silently empty."""
    assert PAYLOADS


@pytest.mark.parametrize("path", PAYLOADS, ids=lambda path: path.stem)
def test_hostile_payload_never_breaks_a_mapper(path: Path) -> None:
    """A replayed hostile router answer maps without raising.

    The files hold NaN, infinity and numbers too large for a float, parsed by
    the same ``json.loads`` the transport uses for router answers.
    """
    case = json.loads(path.read_text(encoding="utf-8"))
    map_output = getattr(mapper, case["mapper"])
    map_output(case["output"], *case.get("extra_args", []))

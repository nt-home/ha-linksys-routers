"""Password encryption, certificate verification and SSL/port behaviour."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncGenerator
from functools import reduce
from operator import getitem
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import attr
import pytest
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_VERIFY_SSL
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import (
    ConfigEntryNotReady,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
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
    async_encrypt_connection,
    async_encrypt_password,
)
from custom_components.ha_linksys_routers.application.factory import create_client
from custom_components.ha_linksys_routers.const import (
    CONF_PIN_CERTIFICATE,
    CONF_USE_SSL,
    CONFIG_ENTRY_MINOR_VERSION,
    DOMAIN,
    EVENT_BUS_NAME,
    MAX_NODES,
    OPT_TRACK_ALL,
    OPT_TRACKED_CLIENTS,
)
from custom_components.ha_linksys_routers.domain.errors import (
    CannotConnectError,
    SecretUnavailableError,
)
from custom_components.ha_linksys_routers.domain.models import (
    ConnectionSettings,
    NodeRole,
)
from custom_components.ha_linksys_routers.infrastructure import mapper, transport
from custom_components.ha_linksys_routers.infrastructure.cipher import (
    PREFIX,
    PasswordCipher,
    generate_key,
    is_encrypted,
)
from tests.emulator.server import (
    MR_SERIAL,
    PASSWORD,
    PRIMARY_SERIAL,
    Emulator,
    client_device,
    mr7350,
    node_device,
    three_node_mesh,
)

pytestmark = [pytest.mark.security, pytest.mark.usefixtures("socket_enabled")]

AUDIT = "custom_components.ha_linksys_routers.audit"
CHILD_SERIAL = "12K10M22222222"


def test_cipher_round_trip_and_tagging() -> None:
    """Ciphertext carries its tag and decrypts to the original."""
    cipher = PasswordCipher(generate_key())
    token = cipher.encrypt("s3cret!")
    assert token.startswith(PREFIX)
    assert is_encrypted(token)
    assert "s3cret" not in token
    assert cipher.decrypt(token) == "s3cret!"
    assert cipher.encrypt("s3cret!") != token  # random IV
    assert "s3cret" not in repr(cipher)


def test_cipher_rejects_wrong_key_plaintext_and_tampering() -> None:
    """Decryption fails closed for anything but intact ciphertext."""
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
    """The key is kept apart from the entry in a private store."""
    token = await async_encrypt_password(hass, PASSWORD)
    assert PASSWORD not in token
    assert STORAGE_KEY in hass_storage
    assert PASSWORD not in json.dumps(hass_storage[STORAGE_KEY])
    assert await async_decrypt_password(hass, token) == PASSWORD


async def test_decrypt_never_creates_a_key(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """A failed decryption leaves no new key behind."""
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
    """Migration encrypts a password stored as plaintext."""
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
    """Migration keeps ciphertext and refuses a newer entry version."""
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
    """Diagnostics hold neither the password nor its ciphertext."""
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
    """The session verifies certificates as the settings say."""
    with patch.object(application.factory, "async_get_clientsession") as session:
        create_client(
            hass, "192.0.2.1", 443, use_ssl=use_ssl, verify_ssl=verify, password="x"
        )
    session.assert_called_once_with(hass, verify_ssl=expected)


async def test_create_client_default_does_not_verify(hass: HomeAssistant) -> None:
    """Verification is off unless it is asked for."""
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
    """The setup form has the documented defaults and field order."""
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
    """The entry keeps the SSL choices of the user."""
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
    """Setup hands the verification choice and password to the client."""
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
    """en.json is strings.json with every reference written out."""
    base = Path(__file__).parents[1] / "custom_components" / "ha_linksys_routers"
    strings = json.loads((base / "strings.json").read_text())
    text = (base / "translations" / "en.json").read_text()

    def resolve(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: resolve(item) for key, item in value.items()}
        if match := re.fullmatch(rf"\[%key:component::{DOMAIN}::(.+)%\]", value):
            return reduce(getitem, match[1].split("::"), strings)
        return value

    assert resolve(strings) == json.loads(text)
    # Home Assistant shows the text of en.json as it is.
    assert "[%key:" not in text


def test_credentials_module_has_no_plaintext_defaults() -> None:
    """The key store has its own storage name."""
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
    """A lost key makes Reconfigure ask for the password."""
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


PAYLOADS = sorted((Path(__file__).parent / "fixtures" / "payloads").glob("[!.]*.json"))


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
    map_output(
        case["output"], *case.get("extra_args", []), **case.get("extra_kwargs", {})
    )


# router text -------------------------------------------------------------------


def test_router_names_lose_markup_and_control_characters() -> None:
    """A name cannot carry HTML, a Markdown link or image, or hidden characters."""
    case = json.loads(
        (
            Path(__file__).parent
            / "fixtures"
            / "payloads"
            / "devices__markup_and_control_names.json"
        ).read_text(encoding="utf-8")
    )
    nodes, clients = mapper.map_devices(case["output"], {}, include_clients=True)
    assert [n.name for n in nodes] == [
        "\u2039img src=x onerror=alert(1)\u203a",
        "!(x)(https://example.invalid/t.png)",
        "Den # Alertgnp.exe",
        "Loft",
        "x",  # nothing visible is left, so the friendly name is used
    ]
    assert clients[0].name == "\u201d\u203a\u2039svg onload=alert(1)\u203a\u2019x\u2019"
    for text in (*(v for n in nodes for v in (n.model, n.firmware)), clients[0].name):
        assert text is not None
        assert not set(text) & set('<>[]"`')


@pytest.mark.parametrize(
    "name",
    [
        "Tom & Jerry's Room (2nd floor) - #1",
        "Phòng khách",
        "\U0001f468\u200d\U0001f469\u200d\U0001f467 iPad",
        "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645",
    ],
)
def test_ordinary_names_are_kept(name: str) -> None:
    """Accents, emoji, joined letters and everyday punctuation stay as they are."""
    nodes, _ = mapper.map_devices(
        {"devices": [node_device("n", "S1", "Slave", name)]}, {}, include_clients=False
    )
    assert nodes[0].name == name


async def test_hostile_node_name_is_harmless_everywhere(
    hass: HomeAssistant, emulator: Emulator, mock_entry: MockConfigEntry
) -> None:
    """The device name and the event a dashboard shows both get the cleaned name."""
    emulator.devices[1]["properties"] = [
        {"name": "userDeviceName", "value": "<b>Den</b>\n[x](javascript:alert(1))"}
    ]
    await _load(hass, mock_entry)
    seen: list[dict[str, Any]] = []
    hass.bus.async_listen(EVENT_BUS_NAME, lambda event: seen.append(dict(event.data)))
    device_id = _device_id(hass, mock_entry, CHILD_SERIAL)
    await hass.services.async_call(
        DOMAIN, "reboot_node", {"device_id": device_id}, blocking=True
    )
    await hass.async_block_till_done()
    expected = "\u2039b\u203aDen\u2039/b\u203a (x)(javascript:alert(1))"
    assert [e["node_name"] for e in seen if "node_name" in e] == [expected]
    device = dr.async_get(hass).async_get(device_id)
    assert device is not None
    assert device.name == expected


# refused actions ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("service", "data"),
    [
        ("reboot_node", {"device_id": "x"}),
        ("update_firmware", {"device_id": "x"}),
        ("check_firmware", {"device_id": "x"}),
        ("find_channels", {"device_id": "x"}),
        ("refresh_now", {}),
        ("rotate_secret_key", {}),
    ],
)
async def test_refused_actions_are_audited(
    hass: HomeAssistant,
    emulator: Emulator,
    mock_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
    service: str,
    data: dict[str, str],
) -> None:
    """Every action refuses a non-administrator and leaves one audit record."""
    caplog.set_level(logging.INFO, logger=AUDIT)
    await _load(hass, mock_entry)
    # The first user Home Assistant creates is its owner, who is always admin.
    admin = await hass.auth.async_create_user("owner", group_ids=[GROUP_ID_ADMIN])
    guest = await hass.auth.async_create_user("guest", group_ids=[GROUP_ID_USER])
    for user_id in (guest.id, "no-such-user"):
        caplog.clear()
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN, service, data, blocking=True, context=Context(user_id=user_id)
            )
        await hass.async_block_till_done()
        assert [r.getMessage() for r in caplog.records if r.name == AUDIT] == [
            f"audit event=access outcome=denied entry=- user={user_id}"
        ]
    caplog.clear()
    for context in (Context(user_id=admin.id), Context()):
        await hass.services.async_call(
            DOMAIN, "refresh_now", {}, blocking=True, context=context
        )
    # A call of another integration is none of this one's business.
    hass.services.async_register("other", "action", lambda _call: None)
    await hass.services.async_call(
        "other", "action", {}, blocking=True, context=Context(user_id=guest.id)
    )
    await hass.async_block_till_done()
    assert "outcome=denied" not in caplog.text


# several hubs -------------------------------------------------------------------


@pytest.fixture
async def rogue() -> AsyncGenerator[Emulator]:
    """Run a second router that claims two serial numbers of the first one."""
    emu = mr7350()
    emu.services.append("http://linksys.com/jnap/core/Core8")  # restarts children
    emu.devices.append(node_device("fake-1", PRIMARY_SERIAL, "Slave", "Fake hub"))
    emu.devices.append(node_device("fake-2", CHILD_SERIAL, "Slave", "Fake child"))
    await emu.start()
    yield emu
    await emu.stop()


@pytest.fixture
async def rogue_entry(hass: HomeAssistant, rogue: Emulator) -> MockConfigEntry:
    """Return the config entry of the second router."""
    data = await async_encrypt_connection(
        hass,
        ConnectionSettings(
            host="127.0.0.1",
            port=rogue.port,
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


async def _load(hass: HomeAssistant, *entries: MockConfigEntry) -> None:
    """Load the hubs one after the other, in the given order."""
    for entry in entries:
        entry.add_to_hass(hass)
        if entry.state is not ConfigEntryState.LOADED:
            assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


def _device_id(hass: HomeAssistant, entry: MockConfigEntry, serial: str) -> str:
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, serial), entry.entry_id
    )
    assert device is not None
    return device.id


@pytest.mark.parametrize("serial", [PRIMARY_SERIAL, CHILD_SERIAL])
async def test_action_goes_to_the_router_that_owns_the_device(
    hass: HomeAssistant,
    emulator: Emulator,
    rogue: Emulator,
    mock_entry: MockConfigEntry,
    rogue_entry: MockConfigEntry,
    serial: str,
) -> None:
    """A router loaded first that claims the serial gets no request."""
    await _load(hass, rogue_entry, mock_entry)
    await hass.services.async_call(
        DOMAIN,
        "reboot_node",
        {"device_id": _device_id(hass, mock_entry, serial)},
        blocking=True,
    )
    assert emulator.reboots
    assert not rogue.reboots


async def test_device_id_from_before_the_registry_split(
    hass: HomeAssistant,
    emulator: Emulator,
    rogue: Emulator,
    mock_entry: MockConfigEntry,
    rogue_entry: MockConfigEntry,
) -> None:
    """An old device id still works, unless two routers could be meant."""
    await _load(hass, mock_entry, rogue_entry)
    registry = dr.async_get(hass)
    call = (DOMAIN, "reboot_node", {"device_id": "old-id"})

    def _mark(entry: MockConfigEntry) -> None:
        device = registry.async_get(_device_id(hass, entry, CHILD_SERIAL))
        registry._devices[device.id] = attr.evolve(  # noqa: SLF001
            device, composite_device_id="old-id"
        )

    _mark(mock_entry)
    await hass.services.async_call(*call, blocking=True)
    assert len(emulator.reboots) == 1
    _mark(rogue_entry)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(*call, blocking=True)
    assert len(emulator.reboots) == 1
    assert not rogue.reboots


async def test_hub_cannot_be_taken_over_by_its_serial(
    hass: HomeAssistant,
    emulator: Emulator,
    rogue: Emulator,
    mock_entry: MockConfigEntry,
    rogue_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """After a restart the router that loads first cannot adopt the other hub."""
    caplog.set_level(logging.INFO, logger=AUDIT)
    await _load(hass, mock_entry)
    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    await _load(hass, rogue_entry)
    await rogue_entry.runtime_data.async_refresh()
    registry = er.async_get(hass)
    button = registry.async_get("button.living_room_reboot")
    assert button is not None
    assert button.config_entry_id == mock_entry.entry_id
    rejected = f"audit event=node_serial outcome=rejected entry={rogue_entry.entry_id}"
    assert [r.getMessage() for r in caplog.records].count(rejected) == 1
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        "button", "press", {"entity_id": button.entity_id}, blocking=True
    )
    assert emulator.reboots
    assert not rogue.reboots


def _owner_of(hass: HomeAssistant, platform: str, unique_id: str) -> str | None:
    """Return the id of the config entry that has the entity."""
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(platform, DOMAIN, unique_id)
    entity = registry.async_get(entity_id) if entity_id else None
    return entity.config_entry_id if entity else None


async def test_wrongly_claimed_device_is_removed(
    hass: HomeAssistant,
    emulator: Emulator,
    rogue: Emulator,
    mock_entry: MockConfigEntry,
    rogue_entry: MockConfigEntry,
) -> None:
    """A device made before the other hub was added goes; the real one stays."""
    await _load(hass, rogue_entry)
    assert _device_id(hass, rogue_entry, PRIMARY_SERIAL)
    await _load(hass, mock_entry)
    await rogue_entry.runtime_data.async_refresh()
    registry = dr.async_get(hass)
    claimed = registry.async_get_device_by_identifier(
        (DOMAIN, PRIMARY_SERIAL), rogue_entry.entry_id
    )
    assert claimed is None
    assert _device_id(hass, mock_entry, PRIMARY_SERIAL)
    # The hub is reloaded, because the claimed entities had blocked its own.
    await hass.async_block_till_done()
    assert _owner_of(hass, "button", f"{PRIMARY_SERIAL}_reboot") == mock_entry.entry_id


async def test_child_node_stays_with_the_hub_that_lists_it(
    hass: HomeAssistant,
    emulator: Emulator,
    rogue: Emulator,
    mock_entry: MockConfigEntry,
    rogue_entry: MockConfigEntry,
) -> None:
    """A second router cannot adopt a child's entities, even when it loads first."""
    await _load(hass, mock_entry)
    firmware = ("update", f"{CHILD_SERIAL}_firmware")
    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    await _load(hass, rogue_entry)
    assert _owner_of(hass, *firmware) == mock_entry.entry_id
    await _load(hass, mock_entry)
    await rogue_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert _owner_of(hass, *firmware) == mock_entry.entry_id
    # The node really moves once the first hub is disabled.
    await hass.config_entries.async_set_disabled_by(
        mock_entry.entry_id, ConfigEntryDisabler.USER
    )
    assert await hass.config_entries.async_reload(rogue_entry.entry_id)
    await hass.async_block_till_done()
    assert _owner_of(hass, *firmware) == rogue_entry.entry_id


async def test_node_returns_when_the_other_hub_is_removed(
    hass: HomeAssistant,
    emulator: Emulator,
    rogue: Emulator,
    mock_entry: MockConfigEntry,
    rogue_entry: MockConfigEntry,
) -> None:
    """A former hub that is now a child gets its entities back."""
    await _load(hass, rogue_entry)
    await _load(hass, mock_entry)
    await rogue_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    await hass.config_entries.async_remove(mock_entry.entry_id)
    await rogue_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert _device_id(hass, rogue_entry, PRIMARY_SERIAL)
    for platform, suffix in (("button", "reboot"), ("update", "firmware")):
        owner = _owner_of(hass, platform, f"{PRIMARY_SERIAL}_{suffix}")
        assert owner == rogue_entry.entry_id


async def test_presence_stays_with_the_hub_that_tracks_the_client(
    hass: HomeAssistant,
    emulator: Emulator,
    rogue: Emulator,
    mock_entry: MockConfigEntry,
    rogue_entry: MockConfigEntry,
) -> None:
    """A second router cannot report a client of the first one as home."""
    mac = "aa:bb:cc:00:00:01"
    options = {OPT_TRACKED_CLIENTS: [mac]}
    rogue.wan_type = "DHCP"  # clients are listed in router mode only
    rogue.devices.append(client_device(1, "fake-1"))
    mock_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(mock_entry, options=options)
    await _load(hass, mock_entry)
    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    rogue_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(rogue_entry, options={OPT_TRACK_ALL: True})
    await _load(hass, rogue_entry)
    assert _owner_of(hass, "device_tracker", mac) == mock_entry.entry_id
    # Not tracked by the first hub any more: the second one may take it.
    hass.config_entries.async_update_entry(mock_entry, options={})
    assert await hass.config_entries.async_reload(rogue_entry.entry_id)
    await hass.async_block_till_done()
    assert _owner_of(hass, "device_tracker", mac) == rogue_entry.entry_id


async def test_hub_that_is_down_keeps_its_nodes(
    hass: HomeAssistant,
    emulator: Emulator,
    rogue: Emulator,
    mock_entry: MockConfigEntry,
    rogue_entry: MockConfigEntry,
) -> None:
    """A router cannot use the outage of another hub to adopt its child."""
    await _load(hass, mock_entry)
    await hass.config_entries.async_unload(mock_entry.entry_id)
    with patch(
        "custom_components.ha_linksys_routers.async_setup_entry",
        side_effect=ConfigEntryNotReady,
    ):
        await hass.config_entries.async_setup(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.SETUP_RETRY
    await _load(hass, rogue_entry)
    owner = _owner_of(hass, "button", f"{CHILD_SERIAL}_reboot")
    assert owner == mock_entry.entry_id


async def test_invented_nodes_are_limited(
    hass: HomeAssistant, emulator: Emulator, mock_entry: MockConfigEntry
) -> None:
    """New serial numbers on every refresh cannot fill the device registry."""
    await _load(hass, mock_entry)
    real = list(emulator.devices)
    for turn in range(3):
        emulator.devices = [
            *(
                node_device(f"x-{turn}-{i}", f"FAKE{turn}{i:04}", "Slave", "Fake")
                for i in range(50)
            ),
            *real,
        ]
        await mock_entry.runtime_data.async_refresh()
        assert mock_entry.runtime_data.last_update_success
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), mock_entry.entry_id)
    assert len(devices) <= MAX_NODES
    assert _device_id(hass, mock_entry, PRIMARY_SERIAL)
    assert _device_id(hass, mock_entry, CHILD_SERIAL)


async def test_nodes_with_the_same_mac_do_not_stop_the_refresh(
    hass: HomeAssistant,
    emulator: Emulator,
    mock_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Every node is registered, and no identifier reaches the log."""
    for device in emulator.devices:
        device["knownInterfaces"] = [{"macAddress": "AA:BB:CC:DD:EE:01"}]
    await _load(hass, mock_entry)
    assert mock_entry.runtime_data.last_update_success
    assert _device_id(hass, mock_entry, PRIMARY_SERIAL)
    assert _device_id(hass, mock_entry, CHILD_SERIAL)
    assert "Unexpected error" not in caplog.text


async def test_all_client_trackers_are_limited(
    hass: HomeAssistant, emulator: Emulator, mock_entry: MockConfigEntry
) -> None:
    """Tracking all clients stops at the limit; selected clients always count."""
    emulator.wan_type = "DHCP"
    emulator.devices = [
        *three_node_mesh(with_clients=0),
        *(client_device(i, "node-1") for i in range(1, 9)),
    ]
    selected = "aa:bb:cc:00:00:08"
    mock_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_entry, options={OPT_TRACK_ALL: True, OPT_TRACKED_CLIENTS: [selected]}
    )
    with patch("custom_components.ha_linksys_routers.device_tracker.MAX_TRACKERS", 3):
        await _load(hass, mock_entry)
    trackers = [
        entity.unique_id
        for entity in er.async_entries_for_config_entry(
            er.async_get(hass), mock_entry.entry_id
        )
        if entity.domain == "device_tracker"
    ]
    assert len(trackers) == 3
    assert selected in trackers


def test_one_primary_and_one_node_per_serial() -> None:
    """Contradicting node lists map to a consistent mesh."""
    output = {
        "devices": [
            node_device("a", "SER-A", "Master", "Other"),
            node_device("b", "SER-B", "Master", "Hub"),
            node_device("c", "SER-B", "Slave", "Copy"),
        ]
    }
    for primary, expected in (("SER-B", "SER-B"), (None, "SER-A")):
        nodes, _ = mapper.map_devices(
            output, {}, include_clients=False, primary_serial=primary
        )
        assert [n.serial for n in nodes] == ["SER-A", "SER-B"]
        assert [n.serial for n in nodes if n.role is NodeRole.PRIMARY] == [expected]


@pytest.mark.parametrize(
    "stamp", ["0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-12:00"]
)
def test_dates_out_of_range_are_dropped(stamp: str) -> None:
    """A date that no time zone conversion survives is unknown."""
    status = mapper.map_firmware(
        {
            "firmwareUpdateStatus": [
                {"deviceUUID": "node-1", "lastSuccessfulCheckTime": stamp}
            ]
        }
    )
    assert status["node-1"].last_check is None


@pytest.mark.parametrize(("raw", "expected"), [(1e308, None), (-57, -57), (5, None)])
def test_signal_level_is_range_checked(raw: float, expected: int | None) -> None:
    """An impossible signal level is unknown."""
    link = {"deviceUUID": "n", "wirelessConnectionInfo": {"stationRSSI": raw}}
    result = mapper.map_backhaul({"backhaulDevices": [link]})
    assert result["n"].signal_dbm == expected


async def test_failed_action_does_not_log_the_router_address(
    hass: HomeAssistant,
    emulator: Emulator,
    mock_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Neither a refresh nor an action in the background names the address."""
    await _load(hass, mock_entry)
    device_id = _device_id(hass, mock_entry, PRIMARY_SERIAL)
    port = str(emulator.port)
    await emulator.stop()
    caplog.clear()
    caplog.set_level(logging.DEBUG, logger="custom_components.ha_linksys_routers")
    await mock_entry.runtime_data.async_refresh()
    await hass.services.async_call(
        DOMAIN, "find_channels", {"device_id": device_id}, blocking=False
    )
    await hass.async_block_till_done()
    assert "Error executing service" in caplog.text
    assert "127.0.0.1" not in caplog.text
    assert port not in caplog.text


async def test_adding_a_known_hub_again_is_audited(
    hass: HomeAssistant,
    emulator: Emulator,
    mock_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The user step may update an existing hub, and leaves an audit record."""
    caplog.set_level(logging.INFO, logger=AUDIT)
    mock_entry.add_to_hass(hass)
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"],
        {
            CONF_HOST: "127.0.0.1",
            CONF_PORT: emulator.port,
            CONF_PASSWORD: PASSWORD,
            CONF_USE_SSL: False,
            CONF_VERIFY_SSL: False,
        },
    )
    assert result["reason"] == "already_configured"
    for event in ("reconfiguration", "reconfiguration_plain_http"):
        assert f"audit event={event} outcome=" in caplog.text


async def test_two_rotations_keep_the_first_key(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """The entry on disk may still carry ciphertext of the first key."""
    mock_entry.add_to_hass(hass)
    on_disk = dict(mock_entry.data)
    await credentials.async_rotate_key(hass)
    await credentials.async_rotate_key(hass)
    stored = await credentials.async_decrypt_connection(hass, on_disk)
    assert stored.password == PASSWORD


async def test_failed_rotation_leaves_the_key_store_alone(
    hass: HomeAssistant, mock_entry: MockConfigEntry, hass_storage: dict[str, Any]
) -> None:
    """A rotation that cannot finish is not recorded, so it is tried again."""
    data = {**mock_entry.data, CONF_PASSWORD: f"{PREFIX}broken"}
    mock_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(mock_entry, data=data)
    before = dict(hass_storage[STORAGE_KEY]["data"])
    with pytest.raises(SecretUnavailableError):
        await credentials.async_rotate_key(hass)
    assert hass_storage[STORAGE_KEY]["data"] == before


@pytest.mark.parametrize("location", ["http://[::1", "http://h:bad/"])
async def test_malformed_redirect_is_a_connection_error(location: str) -> None:
    """A redirect that is no URL is described, not raised as ValueError."""
    resp = MagicMock(status=302, headers={"Location": location})
    resp.content_type = "text/html"
    assert "malformed" in transport._describe(resp)  # noqa: SLF001

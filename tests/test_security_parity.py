"""Audit log, admin checks, key rotation, repair issues and request ordering."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

import aiohttp
import pytest
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_PASSWORD, CONF_VERIFY_SSL
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.ha_linksys_routers.application import credentials
from custom_components.ha_linksys_routers.application.credentials import (
    STORAGE_KEY,
    async_decrypt_password,
    async_encrypt_password,
    async_maintain_keys,
    async_rotate_key,
)
from custom_components.ha_linksys_routers.application.onboarding import async_probe_hub
from custom_components.ha_linksys_routers.const import CONF_USE_SSL, DOMAIN
from custom_components.ha_linksys_routers.domain.errors import (
    ConnectionTimeoutError,
    SecretUnavailableError,
)
from custom_components.ha_linksys_routers.infrastructure.cipher import (
    PasswordCipher,
    generate_key,
)
from custom_components.ha_linksys_routers.infrastructure.linksys_client import (
    LinksysClient,
)
from custom_components.ha_linksys_routers.infrastructure.transport import JnapTransport
from tests.emulator.server import PASSWORD, Emulator

pytestmark = [pytest.mark.security, pytest.mark.usefixtures("socket_enabled")]

AUDIT = "custom_components.ha_linksys_routers.audit"


async def _loaded(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


async def _users(hass: HomeAssistant) -> tuple[str, str]:
    # The first user Home Assistant creates is its owner, who is always admin.
    await hass.auth.async_create_user("owner", group_ids=[GROUP_ID_ADMIN])
    admin = await hass.auth.async_create_user("boss", group_ids=[GROUP_ID_ADMIN])
    guest = await hass.auth.async_create_user("guest", group_ids=[GROUP_ID_USER])
    return admin.id, guest.id


def _audit_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == AUDIT]


# --- authorization -----------------------------------------------------------


@pytest.mark.parametrize(
    ("entity", "counter"),
    [
        ("button.living_room_reboot", "reboots"),
        ("button.living_room_find_channels", "scan_starts"),
        ("button.living_room_check_speed", "speed_starts"),
    ],
)
async def test_buttons_are_admin_only(
    hass: HomeAssistant,
    emulator: Emulator,
    mock_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
    entity: str,
    counter: str,
) -> None:
    """A non-admin pressing a button is refused and audited; an admin succeeds."""
    caplog.set_level(logging.INFO, logger=AUDIT)
    await _loaded(hass, mock_entry)
    admin_id, guest_id = await _users(hass)
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            "button",
            "press",
            {"entity_id": entity},
            blocking=True,
            context=Context(user_id=guest_id),
        )
    assert not getattr(emulator, counter)
    assert any(
        "event=access outcome=denied" in line and f"user={guest_id}" in line
        for line in _audit_lines(caplog)
    )
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": entity},
        blocking=True,
        context=Context(user_id=admin_id),
    )
    assert getattr(emulator, counter)


async def test_internal_caller_may_press_a_button(
    hass: HomeAssistant, emulator: Emulator, mock_entry: MockConfigEntry
) -> None:
    """Calls without a user (automations, scripts) are allowed."""
    await _loaded(hass, mock_entry)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.living_room_reboot"}, blocking=True
    )
    assert emulator.reboots


async def test_a_vanished_user_is_refused(
    hass: HomeAssistant, emulator: Emulator, mock_entry: MockConfigEntry
) -> None:
    """A press by a user who no longer exists is refused."""
    await _loaded(hass, mock_entry)
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            "button",
            "press",
            {"entity_id": "button.living_room_reboot"},
            blocking=True,
            context=Context(user_id="no-such-user"),
        )
    assert emulator.reboots == []


@pytest.mark.parametrize("service", ["refresh_now", "rotate_secret_key"])
async def test_every_action_is_admin_only(
    hass: HomeAssistant,
    emulator: Emulator,
    mock_entry: MockConfigEntry,
    service: str,
) -> None:
    """The remaining actions refuse a user who is not an administrator."""
    await _loaded(hass, mock_entry)
    admin_id, guest_id = await _users(hass)
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN, service, {}, blocking=True, context=Context(user_id=guest_id)
        )
    await hass.services.async_call(
        DOMAIN, service, {}, blocking=True, context=Context(user_id=admin_id)
    )


# --- audit records -----------------------------------------------------------


async def test_audit_records_never_carry_secrets(
    hass: HomeAssistant,
    emulator: Emulator,
    mock_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Audit records never contain a secret."""
    caplog.set_level(logging.DEBUG)
    await _loaded(hass, mock_entry)
    admin_id, _ = await _users(hass)
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": "button.living_room_reboot"},
        blocking=True,
        context=Context(user_id=admin_id),
    )
    lines = _audit_lines(caplog)
    assert f"audit event=setup outcome=success entry={mock_entry.entry_id}" in lines
    assert any(
        line.startswith("audit event=reboot outcome=success")
        and line.endswith(f"user={admin_id}")
        for line in lines
    )
    ciphertext = str(mock_entry.data[CONF_PASSWORD])
    for text in (caplog.text, *lines):
        assert PASSWORD not in text
        assert ciphertext not in text
        assert "127.0.0.1" not in "\n".join(lines)


async def test_failed_reboot_and_failed_auth_are_audited(
    hass: HomeAssistant,
    emulator: Emulator,
    mock_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Failed reboots and sign-ins leave an audit record."""
    caplog.set_level(logging.INFO, logger=AUDIT)
    await _loaded(hass, mock_entry)
    emulator.unknown_actions.add("http://linksys.com/jnap/core/Reboot")
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "button",
            "press",
            {"entity_id": "button.living_room_reboot"},
            blocking=True,
        )
    assert any("event=reboot outcome=failure" in line for line in _audit_lines(caplog))
    emulator.password = "changed"  # noqa: S105
    coordinator = mock_entry.runtime_data
    await coordinator.async_refresh()
    assert any(
        "event=authentication outcome=failure" in line for line in _audit_lines(caplog)
    )


async def test_flows_are_audited(
    hass: HomeAssistant,
    emulator: Emulator,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The configuration flows leave audit records."""
    caplog.set_level(logging.INFO, logger=AUDIT)
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    data = {
        "host": "127.0.0.1",
        "port": emulator.port,
        CONF_USE_SSL: False,
        CONF_VERIFY_SSL: False,
    }
    rejected = await hass.config_entries.flow.async_configure(
        form["flow_id"], {**data, CONF_PASSWORD: "wrong"}
    )
    assert rejected["errors"] == {"base": "invalid_auth"}
    await hass.config_entries.flow.async_configure(
        form["flow_id"], {**data, CONF_PASSWORD: PASSWORD}
    )
    await hass.async_block_till_done()
    lines = _audit_lines(caplog)
    assert "audit event=setup outcome=rejected entry=-" in lines
    assert "audit event=setup_plain_http outcome=accepted entry=-" in lines
    assert not any("wrong" in line or PASSWORD in line for line in lines)


# --- repair issues -----------------------------------------------------------


@pytest.mark.parametrize(
    ("use_ssl", "verify", "plain", "unverified"),
    [
        (False, False, True, False),
        (True, False, False, True),
        (True, True, False, False),
    ],
)
async def test_connection_issues(
    hass: HomeAssistant,
    mock_entry: MockConfigEntry,
    use_ssl: bool,
    verify: bool,
    plain: bool,
    unverified: bool,
) -> None:
    """A weak connection has a repair issue until it is fixed."""
    from custom_components.ha_linksys_routers.application.issues import (  # noqa: PLC0415
        sync_connection_issues,
    )

    mock_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_entry,
        data={**mock_entry.data, CONF_USE_SSL: use_ssl, CONF_VERIFY_SSL: verify},
    )
    sync_connection_issues(hass, mock_entry)
    registry = ir.async_get(hass)
    got = {
        key: registry.async_get_issue(DOMAIN, f"{key}_{mock_entry.entry_id}")
        for key in ("plain_http", "certificate_verification_disabled")
    }
    assert (got["plain_http"] is not None) is plain
    assert (got["certificate_verification_disabled"] is not None) is unverified
    # Fixing the connection clears the issue again.
    hass.config_entries.async_update_entry(
        mock_entry, data={**mock_entry.data, CONF_USE_SSL: True, CONF_VERIFY_SSL: True}
    )
    sync_connection_issues(hass, mock_entry)
    assert not [i for i in registry.issues.values() if i.domain == DOMAIN]


async def test_issues_follow_the_entry_and_go_with_it(
    hass: HomeAssistant, emulator: Emulator, mock_entry: MockConfigEntry
) -> None:
    """Removing the entry removes its repair issues."""
    await _loaded(hass, mock_entry)  # the fixture entry uses plain HTTP
    registry = ir.async_get(hass)
    assert registry.async_get_issue(DOMAIN, f"plain_http_{mock_entry.entry_id}")
    await hass.config_entries.async_remove(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert not [i for i in registry.issues.values() if i.domain == DOMAIN]


# --- key rotation ------------------------------------------------------------


def _stored(hass_storage: dict[str, Any]) -> dict[str, Any]:
    return hass_storage[STORAGE_KEY]["data"]


async def test_new_store_has_a_key_list_and_an_age(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """A new key store records its key and when it was made."""
    await async_encrypt_password(hass, PASSWORD)
    data = _stored(hass_storage)
    assert len(data["keys"]) == 1
    assert datetime.fromisoformat(data["rotated_at"]).tzinfo is not None


async def test_legacy_single_key_store_still_decrypts_and_gets_an_age(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """A key store of the old format keeps working and is upgraded."""
    key = generate_key()
    token = PasswordCipher(key).encrypt(PASSWORD)
    hass_storage[STORAGE_KEY] = {"version": 1, "minor_version": 1, "data": {"key": key}}
    assert await async_decrypt_password(hass, token) == PASSWORD
    assert await async_maintain_keys(hass) is False
    assert _stored(hass_storage)["keys"] == [key]
    assert "rotated_at" in _stored(hass_storage)


async def test_rotation_reencrypts_entries_and_keeps_the_old_key(
    hass: HomeAssistant,
    emulator: Emulator,
    mock_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
) -> None:
    """Rotation re-encrypts every entry and keeps the old key for now."""
    await _loaded(hass, mock_entry)
    before = str(mock_entry.data[CONF_PASSWORD])
    (old_key,) = _stored(hass_storage)["keys"]
    await async_rotate_key(hass)
    after = str(mock_entry.data[CONF_PASSWORD])
    assert after != before
    assert await async_decrypt_password(hass, after) == PASSWORD
    assert await async_decrypt_password(hass, before) == PASSWORD  # old key kept
    keys = _stored(hass_storage)["keys"]
    assert len(keys) == 2
    assert keys[1] == old_key
    assert PASSWORD not in str(hass_storage[STORAGE_KEY])
    # The entry still loads with the rotated ciphertext.
    assert await hass.config_entries.async_reload(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.LOADED


async def _age_keys(hass: HomeAssistant, days: int) -> None:
    store = credentials._store(hass)  # noqa: SLF001
    data = await store.async_load()
    assert isinstance(data, dict)
    data["rotated_at"] = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    await store.async_save(data)


async def test_old_key_is_rotated_automatically_then_retired(
    hass: HomeAssistant,
    emulator: Emulator,
    mock_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A key older than a year is replaced and later removed."""
    caplog.set_level(logging.INFO, logger=AUDIT)
    await _loaded(hass, mock_entry)
    await _age_keys(hass, 366)
    assert await hass.config_entries.async_reload(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.LOADED
    assert len(_stored(hass_storage)["keys"]) == 2
    assert any("event=key_rotation outcome=success" in x for x in _audit_lines(caplog))
    # Too young to retire the old key.
    assert await async_maintain_keys(hass) is False
    assert len(_stored(hass_storage)["keys"]) == 2
    await _age_keys(hass, 2)
    assert await async_maintain_keys(hass) is False
    assert len(_stored(hass_storage)["keys"]) == 1
    assert await async_decrypt_password(hass, str(mock_entry.data[CONF_PASSWORD]))


async def test_old_key_is_kept_while_an_entry_still_needs_it(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """An old key stays while an entry can be read only with it."""
    token = await async_encrypt_password(hass, PASSWORD)
    old = _stored(hass_storage)["keys"][0]
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_PASSWORD: token})
    entry.add_to_hass(hass)
    await async_rotate_key(hass)  # the entry carries the new ciphertext now
    # Pretend the entry file was lost: put back ciphertext of the old key only.
    hass.config_entries.async_update_entry(entry, data={CONF_PASSWORD: token})
    await _age_keys(hass, 2)
    await async_maintain_keys(hass)
    keys = _stored(hass_storage)["keys"]
    assert len(keys) == 2
    assert keys[1] == old
    assert await async_decrypt_password(hass, token) == PASSWORD


async def test_rotation_with_an_unreadable_password_changes_nothing(
    hass: HomeAssistant, emulator: Emulator, hass_storage: dict[str, Any]
) -> None:
    """Rotation stops without changes when a password is unreadable."""
    good = MockConfigEntry(
        domain=DOMAIN, data={CONF_PASSWORD: await async_encrypt_password(hass, "a")}
    )
    bad_token = PasswordCipher(generate_key()).encrypt("b")
    bad = MockConfigEntry(domain=DOMAIN, data={CONF_PASSWORD: bad_token})
    good.add_to_hass(hass)
    bad.add_to_hass(hass)
    first = str(good.data[CONF_PASSWORD])
    with pytest.raises(SecretUnavailableError):
        await async_rotate_key(hass)
    assert good.data[CONF_PASSWORD] == first  # no entry was half-rotated
    assert bad.data[CONF_PASSWORD] == bad_token


async def test_rotate_service_reports_an_unreadable_store(
    hass: HomeAssistant, emulator: Emulator, mock_entry: MockConfigEntry
) -> None:
    """The rotation action reports a key store it cannot read."""
    await _loaded(hass, mock_entry)
    hass.config_entries.async_update_entry(
        mock_entry,
        data={
            **mock_entry.data,
            CONF_PASSWORD: PasswordCipher(generate_key()).encrypt("x"),
        },
    )
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(DOMAIN, "rotate_secret_key", {}, blocking=True)


async def test_concurrent_rotations_and_encryptions_stay_consistent(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """Parallel rotations and encryptions leave readable entries."""
    token = await async_encrypt_password(hass, PASSWORD)
    results = await asyncio.gather(
        async_rotate_key(hass),
        async_encrypt_password(hass, "other"),
        async_decrypt_password(hass, token),
    )
    assert results[2] == PASSWORD
    assert await async_decrypt_password(hass, str(results[1])) == "other"


async def test_removing_the_last_entry_removes_every_key(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """No key is left after the last entry is removed."""
    await async_encrypt_password(hass, PASSWORD)
    await async_rotate_key(hass)
    await credentials.async_remove_key(hass)
    assert STORAGE_KEY not in hass_storage
    with pytest.raises(SecretUnavailableError):
        await async_decrypt_password(hass, "enc:v1:x")


def test_cipher_rotate_and_multi_key() -> None:
    """The cipher reads older keys and rotates to the newest."""
    old, new = generate_key(), generate_key()
    token = PasswordCipher(old).encrypt("pw")
    both = PasswordCipher([new, old])
    assert both.decrypt(token) == "pw"
    fresh = both.rotate(token)
    assert fresh != token
    assert PasswordCipher(new).decrypt(fresh) == "pw"
    with pytest.raises(SecretUnavailableError):
        both.rotate("plain")
    with pytest.raises(SecretUnavailableError):
        both.rotate("enc:v1:garbage")
    with pytest.raises(SecretUnavailableError):
        PasswordCipher([])
    assert "pw" not in repr(both)


# --- request ordering and bounded probe --------------------------------------


async def test_requests_to_one_hub_never_overlap(emulator: Emulator) -> None:
    """One hub has at most one request in flight."""
    emulator.delay = 0.02
    async with aiohttp.ClientSession() as session:
        transport = JnapTransport(
            session, "127.0.0.1", emulator.port, use_ssl=False, password=PASSWORD
        )
        await asyncio.gather(
            *(
                transport.async_call("http://linksys.com/jnap/core/GetDeviceInfo")
                for _ in range(6)
            )
        )
    assert emulator.max_in_flight == 1


async def test_a_failed_request_releases_the_lock(emulator: Emulator) -> None:
    """A failed request does not block the next one."""
    emulator.fail_next = ["500"]
    async with aiohttp.ClientSession() as session:
        transport = JnapTransport(
            session, "127.0.0.1", emulator.port, use_ssl=False, password=PASSWORD
        )
        with pytest.raises(Exception):  # noqa: B017, PT011
            await transport.async_call("http://linksys.com/jnap/core/GetDeviceInfo")
        async with asyncio.timeout(5):
            await transport.async_call("http://linksys.com/jnap/core/GetDeviceInfo")


async def test_probe_is_bounded(emulator: Emulator) -> None:
    """A slow router ends the setup check with a timeout."""
    emulator.delay = 0.2
    async with aiohttp.ClientSession() as session:
        client = LinksysClient(
            JnapTransport(
                session, "127.0.0.1", emulator.port, use_ssl=False, password=PASSWORD
            )
        )
        with (
            patch(
                "custom_components.ha_linksys_routers.application.onboarding."
                "PROBE_TIMEOUT_SECONDS",
                0.05,
            ),
            pytest.raises(ConnectionTimeoutError),
        ):
            await async_probe_hub(client)


async def test_diagnostics_redact_the_port(
    hass: HomeAssistant,
    emulator: Emulator,
    mock_entry: MockConfigEntry,
    hass_client: ClientSessionGenerator,
) -> None:
    """Diagnostics never show the port."""
    await _loaded(hass, mock_entry)
    data = await get_diagnostics_for_config_entry(hass, hass_client, mock_entry)
    assert data["entry"]["data"]["port"] == "**REDACTED**"
    assert data["entry"]["data"][CONF_PASSWORD] == "**REDACTED**"


def test_stored_key_age_tolerates_bad_values() -> None:
    """A malformed key age counts as unknown, and a naive one as UTC."""
    assert credentials._rotated_at({"rotated_at": "not a date"}) is None  # noqa: SLF001
    assert credentials._rotated_at({"rotated_at": 5}) is None  # noqa: SLF001
    naive = credentials._rotated_at({"rotated_at": "2026-01-01T00:00:00"})  # noqa: SLF001
    assert naive is not None
    assert naive.tzinfo is UTC


async def test_setup_survives_a_failed_key_rotation(
    hass: HomeAssistant,
    emulator: Emulator,
    mock_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The entry loads even when the key rotation fails."""
    caplog.set_level(logging.INFO, logger=AUDIT)
    with patch(
        "custom_components.ha_linksys_routers.async_maintain_keys",
        side_effect=SecretUnavailableError,
    ):
        await _loaded(hass, mock_entry)
    assert any("event=key_rotation outcome=failure" in x for x in _audit_lines(caplog))


@pytest.mark.parametrize(
    ("use_ssl", "verify", "expected"),
    [
        (False, False, ["x_plain_http"]),
        (True, False, ["x_certificate_check_off"]),
        (True, True, []),
    ],
)
def test_only_weak_connections_are_audited_when_saved(
    caplog: pytest.LogCaptureFixture, use_ssl: bool, verify: bool, expected: list[str]
) -> None:
    """Saving a connection is audited only when it is weak."""
    from custom_components.ha_linksys_routers.config_flow import (  # noqa: PLC0415
        LinksysConfigFlow,
    )

    caplog.set_level(logging.INFO, logger=AUDIT)
    flow = LinksysConfigFlow()
    flow._data = {CONF_USE_SSL: use_ssl, CONF_VERIFY_SSL: verify}  # noqa: SLF001
    flow._audit_new_settings("x")  # noqa: SLF001
    assert [
        r.getMessage().split()[1].removeprefix("event=")
        for r in caplog.records
        if r.name == AUDIT
    ] == expected

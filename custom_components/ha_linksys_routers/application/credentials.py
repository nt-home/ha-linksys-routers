"""Encrypted storage of the admin password, with key rotation.

The ciphertext lives in the config entry; the keys live in a separate private
store file (``.storage/ha_linksys_routers.key``, mode 0600). The password is
decrypted only at the moment a client is built.

Rotation (SR-004): a new key is saved first, every entry is re-encrypted under
it, and the previous keys are kept for ``KEY_RETIRE_AFTER`` because Home
Assistant writes config entries to disk with a delay. A crash right after a
rotation can therefore never leave ciphertext without its key.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_VERIFY_SSL
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey

from ..const import (
    CONF_PINNED_FINGERPRINT,
    CONF_USE_SSL,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    SENSITIVE_KEYS,
)
from ..domain.errors import SecretUnavailableError
from ..domain.models import ConnectionSettings
from ..domain.validation import is_fingerprint
from ..infrastructure.cipher import PasswordCipher, generate_key, is_encrypted

if TYPE_CHECKING:
    from collections.abc import Mapping

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

STORAGE_KEY = "ha_linksys_routers.key"
STORAGE_VERSION = 1
ROTATION_MAX_AGE = timedelta(days=365)
KEY_RETIRE_AFTER = timedelta(days=1)
_KEYS = "keys"
_LEGACY_KEY = "key"  # 1.3.x stored one key; read it as a one-key list
_ROTATED_AT = "rotated_at"


@dataclass
class _Vault:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    cipher: PasswordCipher | None = None
    keys: list[str] = field(default_factory=list)


_VAULT: HassKey[_Vault] = HassKey("ha_linksys_routers_vault")


def _vault(hass: HomeAssistant) -> _Vault:
    return hass.data.setdefault(_VAULT, _Vault())


def _store(hass: HomeAssistant) -> Store[dict[str, Any]]:
    return Store(hass, STORAGE_VERSION, STORAGE_KEY, private=True)


def _valid_keys(data: object) -> list[str]:
    """Return the stored keys, newest first, or [] when nothing usable is stored."""
    if not isinstance(data, dict):
        return []
    keys = data.get(_KEYS)
    if (
        isinstance(keys, list)
        and keys
        and all(isinstance(key, str) and key for key in keys)
    ):
        return list(keys)
    legacy = data.get(_LEGACY_KEY)
    return [legacy] if isinstance(legacy, str) and legacy else []


def _rotated_at(data: object) -> datetime | None:
    stamp = data.get(_ROTATED_AT) if isinstance(data, dict) else None
    if not isinstance(stamp, str):
        return None
    try:
        rotated = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    return rotated if rotated.tzinfo else rotated.replace(tzinfo=UTC)


def _record(keys: list[str], rotated_at: str | None = None) -> dict[str, Any]:
    return {_KEYS: keys, _ROTATED_AT: rotated_at or datetime.now(UTC).isoformat()}


async def _async_load(hass: HomeAssistant, vault: _Vault, *, create: bool) -> None:
    """Fill the vault from the key store; the caller holds the vault lock."""
    if vault.cipher is not None:
        return
    store = _store(hass)
    keys = _valid_keys(await store.async_load())
    if not keys:
        if not create:
            raise SecretUnavailableError
        keys = [generate_key()]
        await store.async_save(_record(keys))
    vault.cipher = PasswordCipher(keys)
    vault.keys = keys


async def async_encrypt_password(hass: HomeAssistant, secret: str) -> str:
    """Encrypt a value for storage, creating the key on first use."""
    vault = _vault(hass)
    async with vault.lock:
        await _async_load(hass, vault, create=True)
        assert vault.cipher is not None  # noqa: S101
        return vault.cipher.encrypt(secret)


async def async_decrypt_password(hass: HomeAssistant, stored: str) -> str:
    """Decrypt a stored value; never creates a key.

    Raises:
        SecretUnavailableError: If the key is missing or the token is invalid.

    """
    vault = _vault(hass)
    async with vault.lock:
        await _async_load(hass, vault, create=False)
        assert vault.cipher is not None  # noqa: S101
        return vault.cipher.decrypt(stored)


async def async_encrypt_connection(
    hass: HomeAssistant, settings: ConnectionSettings
) -> dict[str, Any]:
    """Return config entry data with host, port and password as ciphertext."""
    data: dict[str, Any] = {
        CONF_HOST: await async_encrypt_password(hass, settings.host),
        CONF_PORT: await async_encrypt_password(hass, str(settings.port)),
        CONF_PASSWORD: await async_encrypt_password(hass, settings.password),
        CONF_USE_SSL: settings.use_ssl,
        CONF_VERIFY_SSL: settings.verify_ssl,
        # Always present, so an update that drops the pin overwrites an old one.
        CONF_PINNED_FINGERPRINT: settings.fingerprint or None,
    }
    return data


async def async_decrypt_connection(
    hass: HomeAssistant, data: Mapping[str, Any]
) -> ConnectionSettings:
    """Decrypt the connection settings of one entry (setup and flows only).

    Raises:
        SecretUnavailableError: A value is missing, unreadable or malformed.

    """
    plain: dict[str, str] = {}
    for key in SENSITIVE_KEYS:
        stored = data.get(key)
        if not isinstance(stored, str):
            raise SecretUnavailableError
        plain[key] = await async_decrypt_password(hass, stored)
    try:
        port = int(plain[CONF_PORT])
    except ValueError as exc:
        raise SecretUnavailableError from exc
    pinned = data.get(CONF_PINNED_FINGERPRINT) or None
    if pinned is not None and not is_fingerprint(pinned):
        # A damaged pin fails closed: never connect without the pin it held.
        raise SecretUnavailableError
    return ConnectionSettings(
        host=plain[CONF_HOST],
        port=port,
        use_ssl=bool(data.get(CONF_USE_SSL, True)),
        verify_ssl=bool(data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)),
        password=plain[CONF_PASSWORD],
        fingerprint=pinned,
    )


def _sensitive(data: Mapping[str, Any]) -> list[str]:
    """Return the keys of ``data`` that hold ciphertext (the password always)."""
    return [
        key
        for key in SENSITIVE_KEYS
        if key == CONF_PASSWORD
        or (isinstance(data.get(key), str) and is_encrypted(data[key]))
    ]


def _reencrypted(
    hass: HomeAssistant, cipher: PasswordCipher
) -> list[tuple[ConfigEntry, dict[str, Any]]]:
    """Return every entry with its data encrypted under the newest key.

    Raises:
        SecretUnavailableError: A stored value is unreadable.

    """
    return [
        (
            entry,
            {
                **entry.data,
                **{
                    k: cipher.rotate(str(entry.data.get(k, "")))
                    for k in _sensitive(entry.data)
                },
            },
        )
        for entry in hass.config_entries.async_entries(DOMAIN)
    ]


async def _async_rotate_locked(hass: HomeAssistant, vault: _Vault) -> None:
    """Re-encrypt every entry under a new key; the caller holds the vault lock."""
    await _async_load(hass, vault, create=False)
    assert vault.cipher is not None  # noqa: S101
    keys = [generate_key(), *vault.keys]
    cipher = PasswordCipher(keys)
    # One bad token aborts here, before the store records a rotation.
    _reencrypted(hass, cipher)
    # The new key is on disk before any entry carries ciphertext made with it.
    # The older keys stay until they retire: the entries on disk may lag behind.
    await _store(hass).async_save(_record(keys))
    vault.cipher = cipher
    vault.keys = keys
    # Again, because an entry may have changed while the store was written.
    for entry, data in _reencrypted(hass, cipher):
        hass.config_entries.async_update_entry(entry, data=data)


async def async_rotate_key(hass: HomeAssistant) -> None:
    """Re-encrypt every entry under a new key (admin action, SR-004).

    Raises:
        SecretUnavailableError: A stored password or the key store is unreadable.

    """
    vault = _vault(hass)
    async with vault.lock:
        await _async_rotate_locked(hass, vault)


async def _async_retire_locked(hass: HomeAssistant, vault: _Vault, data: Any) -> None:
    """Drop the older keys once every entry opens with the newest key alone."""
    newest = _valid_keys(data)[0]
    cipher = PasswordCipher(newest)
    try:
        for entry in hass.config_entries.async_entries(DOMAIN):
            for key in _sensitive(entry.data):
                cipher.decrypt(str(entry.data.get(key, "")))
    except SecretUnavailableError:
        return  # an entry still needs an older key: keep every key in place
    await _store(hass).async_save(_record([newest], data.get(_ROTATED_AT)))
    vault.cipher = cipher
    vault.keys = [newest]


async def async_maintain_keys(hass: HomeAssistant) -> bool:
    """Rotate a key older than a year and retire the previous one.

    The check runs under the vault lock, so entries that set up together rotate
    once, not once each. Returns True when a rotation happened.

    Raises:
        SecretUnavailableError: A stored password is unreadable during a rotation.

    """
    vault = _vault(hass)
    async with vault.lock:
        data = await _store(hass).async_load()
        rotated = _rotated_at(data)
        if rotated is None:  # a 1.3.x store has no age yet: start the clock
            keys = _valid_keys(data)
            if keys:
                await _store(hass).async_save(_record(keys))
            return False
        age = datetime.now(UTC) - rotated
        if age > ROTATION_MAX_AGE:
            await _async_rotate_locked(hass, vault)
            return True
        if age > KEY_RETIRE_AFTER and len(_valid_keys(data)) > 1:
            await _async_retire_locked(hass, vault, data)
        return False


async def async_remove_key(hass: HomeAssistant) -> None:
    """Destroy the key store once no hub entry needs it any more."""
    vault = _vault(hass)
    async with vault.lock:
        vault.cipher = None
        vault.keys = []
        await _store(hass).async_remove()

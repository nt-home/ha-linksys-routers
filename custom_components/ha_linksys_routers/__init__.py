"""Linksys Routers: local JNAP control of Linksys routers."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.const import CONF_VERIFY_SSL
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er

from .application.audit import audit
from .application.credentials import (
    async_decrypt_connection,
    async_encrypt_password,
    async_maintain_keys,
    async_remove_key,
)
from .application.factory import create_client
from .application.issues import (
    sync_certificate_changed_issue,
    sync_connection_issues,
)
from .const import (
    CONFIG_ENTRY_MINOR_VERSION,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    OPT_CLIENT_EVENTS,
    PLATFORMS,
    ROUTER_ONLY_KEYS,
    SENSITIVE_KEYS,
)
from .coordinator import LinksysConfigEntry, LinksysCoordinator, failure_translation
from .domain.errors import (
    AccountLockedError,
    CertificateMismatchError,
    InvalidAuthError,
    LinksysError,
    NotPrimaryNodeError,
    SecretUnavailableError,
)
from .domain.models import NetworkMode
from .infrastructure.cipher import is_encrypted
from .services import async_register_actions

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.device_registry import DeviceEntry
    from homeassistant.helpers.typing import ConfigType

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register integration-wide actions."""
    async_register_actions(hass)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: LinksysConfigEntry) -> bool:
    """Migrate 1.1 -> 1.3: encrypt the password, host and port; add verify_ssl."""
    if entry.version > 1:
        return False
    if entry.minor_version < CONFIG_ENTRY_MINOR_VERSION:
        data = dict(entry.data)
        for key in SENSITIVE_KEYS:
            stored = str(data.get(key, ""))
            if not is_encrypted(stored):
                data[key] = await async_encrypt_password(hass, stored)
        data.setdefault(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)
        hass.config_entries.async_update_entry(
            entry, data=data, minor_version=CONFIG_ENTRY_MINOR_VERSION
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: LinksysConfigEntry) -> bool:
    """Set up a hub from a config entry."""
    try:
        # A key older than a year is replaced before any password is read.
        if await async_maintain_keys(hass):
            audit("key_rotation", "success", entry.entry_id)
    except SecretUnavailableError:
        audit("key_rotation", "failure", entry.entry_id)
    try:
        # Decrypted only now, to build the client; never kept in the entry.
        settings = await async_decrypt_connection(hass, entry.data)
    except SecretUnavailableError as exc:
        audit("setup", "failure", entry.entry_id)
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="secret_unavailable"
        ) from exc
    client = create_client(
        hass,
        settings.host,
        settings.port,
        use_ssl=settings.use_ssl,
        verify_ssl=settings.verify_ssl,
        password=settings.password,
        fingerprint=settings.fingerprint,
    )
    del settings
    try:
        identity = await client.async_get_identity()
    except (InvalidAuthError, AccountLockedError) as exc:
        audit("authentication", "failure", entry.entry_id)
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="invalid_auth"
        ) from exc
    except CertificateMismatchError as exc:
        audit("certificate", "mismatch", entry.entry_id)
        sync_certificate_changed_issue(hass, entry, raised=True)
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key="certificate_changed"
        ) from exc
    except NotPrimaryNodeError as exc:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key="not_primary_node"
        ) from exc
    except LinksysError as exc:
        raise ConfigEntryNotReady(**failure_translation(exc)) from exc
    if identity.serial != entry.unique_id:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key="wrong_hub"
        )

    coordinator = LinksysCoordinator(hass, entry, client, identity)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    sync_connection_issues(hass, entry)
    audit("setup", "success", entry.entry_id)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if coordinator.data.mode is NetworkMode.BRIDGE:
        _prune_router_only_entities(hass, entry)
    elif not entry.options.get(OPT_CLIENT_EVENTS, False):
        _prune_client_event_entities(hass, entry)
    _LOGGER.debug("Hub set up in %s mode", coordinator.data.mode.value)
    return True


def _prune_router_only_entities(hass: HomeAssistant, entry: LinksysConfigEntry) -> None:
    """Remove client entities left over from router mode."""
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        key = entity.unique_id.partition("_")[2]
        if key in ROUTER_ONLY_KEYS or entity.domain == "device_tracker":
            registry.async_remove(entity.entity_id)


def _prune_client_event_entities(
    hass: HomeAssistant, entry: LinksysConfigEntry
) -> None:
    """Remove per-node client event entities once the option is switched off."""
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id.partition("_")[2] == "client_events":
            registry.async_remove(entity.entity_id)


async def async_unload_entry(hass: HomeAssistant, entry: LinksysConfigEntry) -> bool:
    """Unload a hub; coordinator listeners are removed with the platforms."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: LinksysConfigEntry) -> None:
    """Destroy the encryption key when the last hub is removed."""
    if not hass.config_entries.async_entries(DOMAIN):
        await async_remove_key(hass)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: LinksysConfigEntry, device_entry: DeviceEntry
) -> bool:
    """Refuse to remove devices that are still present on the mesh.

    When the entry is not loaded nothing is known to be present, so the
    device may go.
    """
    coordinator: LinksysCoordinator | None = getattr(entry, "runtime_data", None)
    if coordinator is None:
        return True
    serials = {n.serial for n in coordinator.data.nodes}
    return not any(
        domain == DOMAIN and serial in serials
        for domain, serial in device_entry.identifiers
    )

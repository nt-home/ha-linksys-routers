"""Repair issues for a connection that is weaker than it could be."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.const import CONF_VERIFY_SSL
from homeassistant.helpers import issue_registry as ir

from ..const import (
    CONF_PINNED_FINGERPRINT,
    CONF_USE_SSL,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    ISSUE_CERT_VERIFICATION_DISABLED,
    ISSUE_CERTIFICATE_CHANGED,
    ISSUE_PLAIN_HTTP,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant


def _sync(hass: HomeAssistant, entry: ConfigEntry, key: str, *, raised: bool) -> None:
    issue_id = f"{key}_{entry.entry_id}"
    if not raised:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=False,
        config_entry_id=entry.entry_id,
        severity=ir.IssueSeverity.WARNING,
        translation_key=key,
        translation_placeholders={"title": entry.title},
    )


def sync_connection_issues(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Raise or clear the issues about clear-text and unverified connections.

    Over HTTP the admin password crosses the network unencrypted; over HTTPS
    with verification off and no pinned certificate, anyone who can impersonate
    the router receives it.
    """
    use_ssl = bool(entry.data.get(CONF_USE_SSL, True))
    verify = bool(entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL))
    _sync(hass, entry, ISSUE_PLAIN_HTTP, raised=not use_ssl)
    pinned = bool(entry.data.get(CONF_PINNED_FINGERPRINT))
    _sync(
        hass,
        entry,
        ISSUE_CERT_VERIFICATION_DISABLED,
        raised=use_ssl and not verify and not pinned,
    )


def sync_certificate_changed_issue(
    hass: HomeAssistant, entry: ConfigEntry, *, raised: bool
) -> None:
    """Raise or clear the issue for a router certificate that is not the pinned one."""
    _sync(hass, entry, ISSUE_CERTIFICATE_CHANGED, raised=raised)
